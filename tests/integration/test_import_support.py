"""Exercise reader limitations, including nested cycles and retained region blockers."""

import json
import subprocess
import sys
from pathlib import Path

import ezdxf
import pytest

from panelbom.core.dxf_reader import read_dxf
from panelbom.core.models import SourceRole
from panelbom.core.read_support import ImportBlockedError, ImportStatus
from panelbom.core.region_filter import PanelRegion, Rectangle, select_region

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("kind", ["nested", "cycle", "array", "xref", "xref_overlay", "block_text"])
def test_unsupported_blocks_remain_reviewable_but_block_supported_processing(tmp_path, kind):
    document = ezdxf.new("R2018")
    outer = document.blocks.new("OUTER")
    insert_attributes = {}
    if kind == "nested":
        document.blocks.new("INNER")
        outer.add_blockref("INNER", (0, 0))
        code = "nested_insert_not_expanded"
    elif kind == "cycle":
        outer.add_blockref("OUTER", (0, 0))
        code = "nested_insert_not_expanded"
    elif kind == "array":
        # A declared array is flagged even when zero spacing makes instances coincide.
        insert_attributes = {"column_count": 3, "column_spacing": 0}
        code = "minsert_not_expanded"
    elif kind in {"xref", "xref_overlay"}:
        outer.block.dxf.flags = 4 if kind == "xref" else 8
        outer.block.dxf.xref_path = "does-not-exist.dwg"
        code = "xref_not_read"
    else:
        outer.add_text("Source text inside block")
        code = "block_content_not_read"
    document.modelspace().add_blockref("OUTER", (5, 5), dxfattribs=insert_attributes)
    path = tmp_path / "limited.dxf"
    document.saveas(path)
    result = read_dxf(path)
    assert len(result.sources) == 1
    assert code in dict(result.support.issue_counts)
    assert result.support.status is ImportStatus.BLOCKED
    with pytest.raises(ImportBlockedError):
        result.support.require_no_blockers()
    for bounds in [Rectangle(0, 0, 10, 10), Rectangle(20, 20, 30, 30)]:
        selected = select_region(result, PanelRegion(
            "selected", "A", result.drawing, bounds, SourceRole.PRIMARY
        ))
        assert selected.read_issues == result.issues
        with pytest.raises(ImportBlockedError):
            selected.support.require_no_blockers()
    assert not (tmp_path / "does-not-exist.dwg").exists()


def test_embedded_attribute_mtext_blocks_supported_processing(tmp_path):
    document = ezdxf.new("R2018")
    document.blocks.new("DEVICE")
    modelspace = document.modelspace()
    reference = modelspace.add_blockref("DEVICE", (0, 0))
    attribute = reference.add_attrib("NOTES", "")
    mtext = modelspace.add_mtext("First line\\PSecond line")
    attribute.set_mtext(mtext)
    modelspace.delete_entity(mtext)
    path = tmp_path / "multiline_attribute.dxf"
    document.saveas(path)
    result = read_dxf(path)
    assert len(result.sources) == 1
    assert "attribute_mtext_not_read" in dict(result.support.issue_counts)
    with pytest.raises(ImportBlockedError):
        result.support.require_no_blockers()


def test_cli_declares_capabilities_and_explains_blocking_issues(tmp_path):
    document = ezdxf.new("R2018")
    document.layouts.get("Layout1").add_text("Paper source")
    path = tmp_path / "paper.dxf"
    document.saveas(path)
    completed = subprocess.run([
        sys.executable, str(ROOT / "scripts/inspect_dxf.py"), str(path),
        "--bounds", "0", "0", "10", "10", "--panel-id", "A",
    ], capture_output=True, encoding="utf-8", timeout=30)
    assert completed.returncode == 2
    summary = json.loads(completed.stdout)
    assert summary["support"]["scope_id"] == "dxf-modelspace-v1"
    assert summary["support"]["status"] == "blocked"
    assert summary["support"]["issue_counts"] == {"paperspace_not_read": 1}
    assert summary["support"]["blocking_issue_count"] == 1
    assert summary["selection"]["source_count"] == 0
    levels = {c["feature"]: c["level"] for c in summary["support"]["capabilities"]}
    assert levels["nested_blocks"] == levels["minsert"] == levels["xref"] == "unsupported"
    assert "Modelspace" in summary["issues"][0]["action"]
