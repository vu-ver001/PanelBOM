"""Run the synthetic DXF through review, BOM, Excel export, and reopen checks."""

import json
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import load_workbook

from panelbom.core.bom_builder import build_bom
from panelbom.core.candidate_extractor import extract_candidates
from panelbom.core.dxf_reader import read_dxf
from panelbom.core.excel_exporter import export_bom_to_excel
from panelbom.core.models import ConfirmedDevice, SourceRole
from panelbom.core.region_filter import PanelRegion, Rectangle, select_region
from panelbom.ui.review_table_model import ReviewTableModel

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests/fixtures/dxf/synthetic_panel_v1.dxf"
EXPECTED = ROOT / "tests/fixtures/expected/synthetic_panel_v1.json"
DRAFT_STATUS = "BẢN NHÁP — CÒN MỤC CHƯA XỬ LÝ"
FINAL_STATUS = "BẢN XÁC NHẬN"
BOM_HEADERS = (
    "STT",
    "Mã hàng",
    "Tên thiết bị",
    "Thông số",
    "Đơn vị",
    "Số lượng",
    "Căn cứ nguồn CAD",
)
PROVENANCE_HEADERS = (
    "Dòng BOM tham chiếu",
    "Handle CAD",
    "Layer",
    "Tọa độ WCS",
    "Người rà soát",
    "Căn cứ số lượng",
)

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


def quantities_by_code(worksheet, line_count):
    quantities = {}
    for row in range(8, 8 + line_count):
        quantities[worksheet.cell(row, 2).value] = worksheet.cell(row, 6).value
    return quantities


def test_fixture_draft_exports_bom_and_full_provenance(tmp_path, fixture_data):
    expected, imported = fixture_data
    scenario = expected["manual_review_scenario"]
    candidates = candidates_for(imported, expected, scenario["region_id"], "A")
    model = ReviewTableModel(candidates)
    confirm_tags(model, scenario["confirmed_tags"])
    bom = build_bom(review_items(model))
    path = tmp_path / "synthetic-draft.xlsx"

    result = export_bom_to_excel(
        bom,
        path,
        drawing_info=imported.drawing,
    )

    assert result.lines_exported == 3
    assert result.total_quantity == Decimal("4")
    assert result.is_final is False
    workbook = load_workbook(path)
    sheet = workbook["BOM"]
    assert sheet["B2"].value == "A"
    assert sheet["B3"].value == imported.drawing.name
    assert sheet["B4"].value == imported.drawing.sha256
    assert sheet["B5"].value == DRAFT_STATUS
    assert tuple(sheet.cell(7, column).value for column in range(1, 8)) == BOM_HEADERS
    assert quantities_by_code(sheet, 3) == {
        "DEMO-MCCB-100": 1,
        "DEMO-MCB-16": 2,
        "DEMO-MCCB-50": 1,
    }
    for row in range(8, 11):
        assert isinstance(sheet.cell(row, 6).value, (int, float))
        assert sheet.cell(row, 6).data_type == "n"
    assert sheet["G9"].value.startswith("Q1, Q2 (handles: ")

    provenance = workbook["TruyNguyon"]
    assert provenance["B2"].value == DRAFT_STATUS
    assert tuple(
        provenance.cell(4, column).value for column in range(1, 7)
    ) == PROVENANCE_HEADERS
    confirmed = [
        item for item in review_items(model) if isinstance(item, ConfirmedDevice)
    ]
    assert len(confirmed) == 4
    assert [
        provenance.cell(row, 2).value for row in range(5, 9)
    ] == [item.candidate.source.handle for item in confirmed]
    assert [
        provenance.cell(row, 1).value for row in range(5, 9)
    ] == [item.candidate.details.product_code for item in confirmed]
    assert [
        provenance.cell(row, 3).value for row in range(5, 9)
    ] == [item.candidate.source.layer for item in confirmed]
    for row in range(5, 9):
        assert provenance.cell(row, 4).value.startswith("(")
        assert provenance.cell(row, 5).value == "reviewer"
        assert provenance.cell(row, 6).value


def test_fixture_final_export_after_excluding_q3(tmp_path, fixture_data):
    expected, imported = fixture_data
    scenario = expected["manual_review_scenario"]
    candidates = candidates_for(imported, expected, scenario["region_id"], "A")
    model = ReviewTableModel(candidates)
    confirm_tags(model, scenario["confirmed_tags"])
    model.exclude_item(
        row_for_tag(model, "Q3"), "reviewer", "Q3 has no product code or specification"
    )
    bom = build_bom(review_items(model))
    path = tmp_path / "synthetic-final.xlsx"

    result = export_bom_to_excel(
        bom,
        path,
        drawing_info=imported.drawing,
        require_final=True,
    )

    assert result.is_final is True
    assert result.lines_exported == 3
    assert result.total_quantity == Decimal("4")
    workbook = load_workbook(path)
    assert workbook["BOM"]["B5"].value == FINAL_STATUS
    assert workbook["TruyNguyon"]["B2"].value == FINAL_STATUS
    assert quantities_by_code(workbook["BOM"], 3) == {
        "DEMO-MCCB-100": 1,
        "DEMO-MCB-16": 2,
        "DEMO-MCCB-50": 1,
    }
    assert workbook["TruyNguyon"].max_row == 8
