"""Run the fixture from DXF through review state to the final BOM aggregation."""

import json
from decimal import Decimal
from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from panelbom.core.bom_builder import build_bom
from panelbom.core.candidate_extractor import extract_candidates
from panelbom.core.dxf_reader import read_dxf
from panelbom.core.models import SourceRole
from panelbom.core.region_filter import PanelRegion, Rectangle, select_region
from panelbom.ui.review_table_model import ReviewTableModel

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests/fixtures/dxf/synthetic_panel_v1.dxf"
EXPECTED = ROOT / "tests/fixtures/expected/synthetic_panel_v1.json"

pytestmark = pytest.mark.usefixtures("qapp")


@pytest.fixture(scope="module")
def fixture_data():
    return json.loads(EXPECTED.read_text(encoding="utf-8")), read_dxf(FIXTURE)


def candidates_for(imported, expected, region_id, panel_id):
    row = next(item for item in expected["regions"] if item["id"] == region_id)
    region = PanelRegion(
        row["id"],
        panel_id,
        imported.drawing,
        Rectangle(*row["bounds"]),
        SourceRole(row["role"]),
        (row["layer"],),
    )
    return extract_candidates(select_region(imported, region)).candidates


def tag_of(candidate):
    attributes = {item.tag: item.text for item in candidate.source.attributes}
    return attributes["TAG"]


def row_for_tag(model, tag):
    for row in range(model.rowCount()):
        if tag_of(model.candidate_for(row)) == tag:
            return row
    raise AssertionError(f"Missing review row for TAG={tag!r}")


def review_items(model):
    return tuple(model.get_item(row) for row in range(model.rowCount()))


def confirm_tags(model, tags):
    for tag in tags:
        row = row_for_tag(model, tag)
        model.confirm_item(row, "reviewer", f"{tag} in region A")


def quantities_by_code(result):
    return {line.product_code: line.quantity for line in result.lines}


def test_manual_review_scenario_matches_fixture_bom(fixture_data):
    expected, imported = fixture_data
    scenario = expected["manual_review_scenario"]
    candidates = candidates_for(imported, expected, scenario["region_id"], "A")
    model = ReviewTableModel(candidates)
    confirm_tags(model, scenario["confirmed_tags"])

    result = build_bom(review_items(model))

    expected_quantities = {
        code: Decimal(str(quantity))
        for code, quantity in scenario["expected_confirmed_quantities_by_code"].items()
    }
    assert quantities_by_code(result) == expected_quantities
    assert [line.product_code for line in result.lines] == list(expected_quantities)
    assert result.total_items == len(scenario["confirmed_tags"]) == 4
    assert result.total_quantity == Decimal("4")
    assert result.pending_count == len(scenario["pending_tags"]) == 1
    assert result.excluded_count == 0
    assert result.is_final is scenario["final_export_allowed"] is False
    assert result.conflicts == ()

    mcb16 = next(line for line in result.lines if line.product_code == "DEMO-MCB-16")
    assert mcb16.quantity == Decimal("2")
    assert [tag_of(item.candidate) for item in mcb16.contributions] == ["Q1", "Q2"]
    q1 = mcb16.contributions[0]
    assert q1.candidate.source.handle
    assert q1.candidate.source.layer == "DEMO_PRIMARY_A"
    assert q1.candidate.source.position == (35, 60, 0)
    assert q1.candidate.source.drawing.sha256 == imported.drawing.sha256


def test_excluding_q3_makes_bom_final(fixture_data):
    expected, imported = fixture_data
    scenario = expected["manual_review_scenario"]
    candidates = candidates_for(imported, expected, scenario["region_id"], "A")
    model = ReviewTableModel(candidates)
    confirm_tags(model, scenario["confirmed_tags"])
    q3_row = row_for_tag(model, "Q3")
    model.exclude_item(q3_row, "reviewer", "Q3 lacks product code and specification")

    result = build_bom(review_items(model))

    assert result.is_final is True
    assert result.pending_count == 0
    assert result.excluded_count == 1
    assert result.total_items == 4
    assert quantities_by_code(result) == {
        "DEMO-MCCB-100": Decimal("1"),
        "DEMO-MCB-16": Decimal("2"),
        "DEMO-MCCB-50": Decimal("1"),
    }


def test_editing_and_confirming_q3_makes_bom_final(fixture_data):
    expected, imported = fixture_data
    scenario = expected["manual_review_scenario"]
    candidates = candidates_for(imported, expected, scenario["region_id"], "A")
    model = ReviewTableModel(candidates)
    confirm_tags(model, scenario["confirmed_tags"])
    q3_row = row_for_tag(model, "Q3")

    assert model.setData(
        model.index(q3_row, 3), "DEMO-MCB-16", Qt.ItemDataRole.EditRole
    )
    assert model.setData(
        model.index(q3_row, 4), "1P 16A", Qt.ItemDataRole.EditRole
    )
    model.confirm_item(q3_row, "reviewer", "Q3 completed and checked")

    result = build_bom(review_items(model))

    assert result.is_final is True
    assert result.pending_count == 0
    assert result.excluded_count == 0
    assert result.total_items == 5
    mcb16 = next(line for line in result.lines if line.product_code == "DEMO-MCB-16")
    assert mcb16.quantity == Decimal("3")
    assert [tag_of(item.candidate) for item in mcb16.contributions] == [
        "Q1",
        "Q2",
        "Q3",
    ]
