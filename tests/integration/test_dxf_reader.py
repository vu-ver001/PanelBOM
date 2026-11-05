"""Test the production DXF reader against independent fixtures and boundary cases."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import ezdxf
import pytest

from panelbom.core.dxf_reader import DxfReadError, read_dxf
from panelbom.core.models import CadEntityType

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests/fixtures/dxf/synthetic_panel_v1.dxf"
ORACLE = ROOT / "tests/fixtures/expected/synthetic_panel_v1.json"


def test_reader_matches_oracle_and_preserves_source_file():
    before = FIXTURE.read_bytes()
    expected = json.loads(ORACLE.read_text(encoding="utf-8"))
    result = read_dxf(FIXTURE)
    assert FIXTURE.read_bytes() == before
    assert result.drawing.sha256 == hashlib.sha256(before).hexdigest()
    assert result.dxf_version == expected["dxf_version"]
    assert dict(result.modelspace_counts) == expected["modelspace_counts"]
    assert dict(result.ignored_counts) == {"LWPOLYLINE": 3}
    assert not result.issues
    assert len(result.sources) == 13
    assert len({s.source_key for s in result.sources}) == 13
    actual = {(s.layer, dict((a.tag, a.text) for a in s.attributes)["TAG"]): s
              for s in result.sources if s.entity_type is CadEntityType.INSERT}
    for row in expected["occurrences"]:
        source = actual[(row["layer"], row["attributes"]["TAG"])]
        assert source.position == tuple(row["position"])
        assert [(a.tag, a.text) for a in source.attributes] == list(row["attributes"].items())
        assert source.drawing == result.drawing
        assert source.block_name == "DEMO_DEVICE"
    assert {s.raw_text for s in result.sources if s.entity_type is CadEntityType.TEXT} == (
        set(expected["texts"])
    )
    assert [s.raw_text for s in result.sources if s.entity_type is CadEntityType.MTEXT] == (
        [expected["raw_mtext"]]
    )


@pytest.mark.parametrize("case", ["missing", "directory", "dwg", "garbage", "truncated",
                                  "bad_encoding", "binary"])
def test_file_errors_are_explicit(tmp_path, case):
    path = tmp_path / "input.dxf"
    if case == "directory":
        path.mkdir()
    elif case == "dwg":
        path = tmp_path / "input.dwg"
        path.write_bytes(b"AC1021")
    elif case == "garbage":
        path.write_bytes(b"not a DXF\n0\nEOF\n")
    elif case == "truncated":
        path.write_bytes(FIXTURE.read_bytes()[:-20])
    elif case == "bad_encoding":
        path.write_bytes(FIXTURE.read_bytes().replace(b"DEMO_DEVICE", b"\xffEMO_DEVICE"))
    elif case == "binary":
        path.write_bytes(b"AutoCAD Binary DXF\r\n\x1a\x00")
    with pytest.raises(DxfReadError):
        read_dxf(path)


def test_ocs_anchors_are_converted_to_world_coordinates(tmp_path):
    document = ezdxf.new("R2018")
    document.blocks.new("EMPTY")
    attributes = {"insert": (3, 4, 0), "extrusion": (0, 0, -1)}
    document.modelspace().add_text("OCS", dxfattribs=attributes)
    document.modelspace().add_blockref("EMPTY", (3, 4, 0), dxfattribs={"extrusion": (0, 0, -1)})
    document.modelspace().add_mtext("WCS", dxfattribs={"insert": (3, 4, 0)})
    path = tmp_path / "ocs.dxf"
    document.saveas(path)
    result = read_dxf(path)
    assert not result.issues
    assert [s.position for s in result.sources] == [(-3, 4, 0), (-3, 4, 0), (3, 4, 0)]


@pytest.mark.parametrize("newline", [b"\n", b"\r\n", b"\r"])
def test_line_endings_do_not_silently_empty_the_drawing(tmp_path, newline):
    snapshot = FIXTURE.read_bytes().replace(b"\n", newline)
    path = tmp_path / "line_endings.dxf"
    path.write_bytes(snapshot)
    result = read_dxf(path)
    assert result.dxf_version == "AC1032"
    assert len(result.sources) == 13
    assert not result.issues
    assert result.drawing.sha256 == hashlib.sha256(snapshot).hexdigest()


def test_empty_drawing_and_legacy_encoding(tmp_path):
    path = tmp_path / "legacy.dxf"
    document = ezdxf.new("R2000")
    document.saveas(path)
    assert not read_dxf(path).sources
    document.modelspace().add_text("Café €")
    document.saveas(path)
    result = read_dxf(path)
    assert result.sources[0].raw_text == "Café €"


def test_duplicate_and_blank_attributes_are_preserved(tmp_path):
    document = ezdxf.new("R2018")
    document.blocks.new("EMPTY")
    reference = document.modelspace().add_blockref("EMPTY", (0, 0))
    reference.add_attrib("CODE", "")
    reference.add_attrib("CODE", "  second  ")
    path = tmp_path / "attributes.dxf"
    document.saveas(path)
    result = read_dxf(path)
    assert [(a.tag, a.text) for a in result.sources[0].attributes] == [
        ("CODE", ""), ("CODE", "  second  ")
    ]


def test_unsupported_scopes_are_reported_without_expanding(tmp_path):
    document = ezdxf.new("R2018")
    inner = document.blocks.new("INNER")
    inner.add_text("Hidden text")
    outer = document.blocks.new("OUTER")
    outer.add_blockref("INNER", (0, 0))
    document.modelspace().add_blockref("OUTER", (0, 0), dxfattribs={
        "row_count": 2, "row_spacing": 10,
    })
    document.blocks.new("EXTERNAL", dxfattribs={"flags": 4, "xref_path": "synthetic.dwg"})
    document.modelspace().add_blockref("EXTERNAL", (10, 0))
    document.layouts.get("Layout1").add_text("Paper source")
    path = tmp_path / "limited.dxf"
    document.saveas(path)
    result = read_dxf(path)
    assert len(result.sources) == 2
    assert result.has_issues
    assert {issue.code for issue in result.issues} >= {
        "nested_insert_not_expanded", "minsert_not_expanded", "xref_not_read", "paperspace_not_read"
    }


def test_hash_and_parser_use_the_same_byte_snapshot(tmp_path, monkeypatch):
    path = tmp_path / "changing.dxf"
    original = FIXTURE.read_bytes()
    path.write_bytes(original)
    original_read = ezdxf.read

    def change_disk_then_parse(stream):
        path.write_bytes(original.replace(b"DEMO-MCB-16", b"DEMO-MCB-99"))
        return original_read(stream)

    monkeypatch.setattr(ezdxf, "read", change_disk_then_parse)
    result = read_dxf(path)
    assert path.read_bytes() != original
    assert result.drawing.sha256 == hashlib.sha256(original).hexdigest()
    assert "DEMO-MCB-16" in {a.text for s in result.sources for a in s.attributes}
    assert "DEMO-MCB-99" not in {a.text for s in result.sources for a in s.attributes}


def test_missing_block_and_unhandled_entity_are_visible(tmp_path):
    document = ezdxf.new("R2018")
    document.modelspace().add_blockref("MISSING", (0, 0))
    document.modelspace().add_ray((0, 0), (1, 0))
    path = tmp_path / "missing_block.dxf"
    document.saveas(path)
    result = read_dxf(path)
    assert len(result.sources) == 1
    assert {issue.code for issue in result.issues} == {"missing_block", "unsupported_entity"}
    assert dict(result.ignored_counts) == {"RAY": 1}


def test_invalid_occurrence_does_not_disappear_silently(tmp_path):
    document = ezdxf.new("R2018")
    invalid = document.modelspace().add_text("Invalid position", dxfattribs={
        "insert": (float("nan"), 0, 0),
    })
    document.modelspace().add_text("Good source")
    path = tmp_path / "invalid_occurrence.dxf"
    document.saveas(path)
    result = read_dxf(path)
    assert [s.raw_text for s in result.sources] == ["Good source"]
    assert result.issues[0].code == "invalid_source"
    assert result.issues[0].handle == invalid.dxf.handle


def test_inventory_cli_reports_sources_not_device_counts(tmp_path):
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/inspect_dxf.py"), str(FIXTURE)],
        cwd=tmp_path, capture_output=True, encoding="utf-8", timeout=30,
    )
    assert result.returncode == 0, result.stderr
    summary = json.loads(result.stdout)
    assert summary["source_count"] == 13
    assert summary["source_counts"] == {"INSERT": 8, "TEXT": 4, "MTEXT": 1}
    assert summary["ignored_counts"] == {"LWPOLYLINE": 3}
    assert not summary["issues"]


@pytest.mark.parametrize("mode,exit_code", [("missing", 1), ("partial", 2)])
def test_inventory_cli_propagates_errors_and_issues(tmp_path, mode, exit_code):
    path = tmp_path / "input.dxf"
    if mode == "partial":
        document = ezdxf.new("R2018")
        document.layouts.get("Layout1").add_text("Paper source")
        document.saveas(path)
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/inspect_dxf.py"), str(path)],
        capture_output=True, encoding="utf-8", timeout=30,
    )
    assert result.returncode == exit_code
    if mode == "partial":
        assert json.loads(result.stdout)["issues"][0]["code"] == "paperspace_not_read"
    else:
        assert "Cannot open DXF" in result.stderr
