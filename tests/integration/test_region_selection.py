"""Use the production reader and filter against independent region answers."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from panelbom.core.dxf_reader import read_dxf
from panelbom.core.models import CadEntityType, SourceRole
from panelbom.core.region_filter import PanelRegion, Rectangle, select_region

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests/fixtures/dxf/synthetic_panel_v1.dxf"


def test_reader_and_filter_match_handwritten_regions():
    expected = json.loads(
        (ROOT / "tests/fixtures/expected/synthetic_panel_v1.json").read_text(encoding="utf-8")
    )
    imported = read_dxf(FIXTURE)
    selections = {}
    for row in expected["regions"]:
        region = PanelRegion(row["id"], "B" if row["id"] == "B" else "A", imported.drawing,
                             Rectangle(*row["bounds"]), SourceRole(row["role"]), (row["layer"],))
        selected = select_region(imported, region)
        assert {dict((a.tag, a.text) for a in s.attributes)["TAG"] for s in selected.sources} == (
            set(row["expected_tags"])
        )
        selections[row["id"]] = selected
    assert len(selections["A"].sources) == 5
    assert len(selections["B"].sources) == len(selections["A_COMPARISON"].sources) == 1
    assert {s.source_key for s in selections["A"].sources}.isdisjoint(
        s.source_key for s in selections["B"].sources
    )
    # Including notes must not automatically identify their words as devices.
    all_layers = select_region(imported, PanelRegion(
        "A-all", "A", imported.drawing, Rectangle(0, 0, 100, 80), SourceRole.PRIMARY
    ))
    assert len(all_layers.sources) == 8
    assert sum(s.entity_type is CadEntityType.INSERT for s in all_layers.sources) == 5


def test_selection_cli_keeps_file_totals_separate_from_region_counts():
    result = subprocess.run([
        sys.executable, str(ROOT / "scripts/inspect_dxf.py"), str(FIXTURE),
        "--bounds", "0", "0", "100", "80", "--panel-id", "A", "--layer", "DEMO_PRIMARY_A",
    ], capture_output=True, encoding="utf-8", timeout=30)
    assert result.returncode == 0, result.stderr
    summary = json.loads(result.stdout)
    assert summary["source_count"] == 13
    assert summary["selection"]["source_count"] == 5
    assert summary["selection"]["source_counts"] == {"INSERT": 5}
    assert summary["selection"]["role"] == "primary"


@pytest.mark.parametrize("options", [
    ["--bounds", "0", "0", "100", "80"],
    ["--panel-id", "A"],
    ["--bounds", "0", "0", "0", "80", "--panel-id", "A"],
    ["--bounds", "0", "0", "100", "80", "--panel-id", "A", "--layer", " "],
])
def test_bad_selection_cli_input_has_no_traceback(options):
    result = subprocess.run([
        sys.executable, str(ROOT / "scripts/inspect_dxf.py"), str(FIXTURE), *options,
    ], capture_output=True, encoding="utf-8", timeout=30)
    assert result.returncode == 2
    assert "Traceback" not in result.stderr
