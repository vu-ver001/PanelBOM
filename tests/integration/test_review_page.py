"""Exercise the review page offscreen through the production fixture pipeline."""

import json
from decimal import Decimal
from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from panelbom.core.candidate_extractor import extract_candidates
from panelbom.core.dxf_reader import read_dxf
from panelbom.core.models import (
    ConfirmedDevice,
    DeviceCandidate,
    ExcludedDevice,
    ReviewStatus,
    SourceRole,
)
from panelbom.core.region_filter import PanelRegion, Rectangle, select_region
from panelbom.ui.main_window import MainWindow
from panelbom.ui.pages.review_page import ReviewPage

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests/fixtures/dxf/synthetic_panel_v1.dxf"
EXPECTED = ROOT / "tests/fixtures/expected/synthetic_panel_v1.json"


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


def row_for(model, tag, role=None):
    for row in range(model.rowCount()):
        if model.data(model.index(row, 0)) != tag:
            continue
        if role is None or model.data(model.index(row, 8)) == role:
            return row
    raise AssertionError(f"Missing row for TAG={tag!r}, role={role!r}")


def set_review_inputs(page, reviewer="Người kiểm tra", evidence="1 lần chèn trong vùng A"):
    page.reviewer_input.setText(reviewer)
    page.evidence_input.setText(evidence)


@pytest.fixture
def page(qapp):
    widget = ReviewPage()
    widget.show()
    qapp.processEvents()
    yield widget
    widget.close()


def test_page_lists_candidates_and_inspects_full_source_evidence(
    qapp, page, fixture_data
):
    expected, imported = fixture_data
    candidates = candidates_for(imported, expected, "A", "A")
    page.load_candidates(candidates)
    qapp.processEvents()

    assert isinstance(candidates[0], DeviceCandidate)
    assert page.model.rowCount() == len(candidates) == 5
    assert page.table.model() is page.model
    assert "Tổng: 5" in page.summary_label.text()
    assert "PENDING: 5" in page.summary_label.text()
    assert "CONFIRMED: 0" in page.summary_label.text()
    assert "EXCLUDED: 0" in page.summary_label.text()
    assert "Thiếu trường: 1" in page.summary_label.text()

    row = row_for(page.model, "Q0")
    page.table.selectRow(row)
    qapp.processEvents()
    source = candidates[row].source
    assert page.source_view.handle_value.text() == source.handle
    assert page.source_view.layer_value.text() == source.layer
    assert page.source_view.position_value.text() == "(10, 60, 0)"
    assert page.source_view.block_value.text() == source.block_name
    assert source.drawing.name in page.source_view.drawing_value.text()
    assert page.source_view.attribute_table.rowCount() == len(source.attributes)
    actual = [
        (
            page.source_view.attribute_table.item(index, 0).text(),
            page.source_view.attribute_table.item(index, 1).text(),
        )
        for index in range(page.source_view.attribute_table.rowCount())
    ]
    assert actual == [(item.tag, item.text) for item in source.attributes]


def test_editing_updates_model_and_invalid_quantity_keeps_previous_value(
    qapp, page, fixture_data
):
    expected, imported = fixture_data
    candidates = candidates_for(imported, expected, "A", "A")
    page.load_candidates(candidates)
    row = row_for(page.model, "Q3")
    quantity_index = page.model.index(row, 6)
    before = page.model.data(quantity_index)

    for invalid in ("abc", "0", "-1", ""):
        assert not page.model.setData(quantity_index, invalid, Qt.ItemDataRole.EditRole)
        assert page.model.data(quantity_index) == before
        assert "số lượng" in page.message_label.text().lower()

    assert page.model.setData(quantity_index, "2.5", Qt.ItemDataRole.EditRole)
    assert page.model.data(quantity_index) == "2.5"
    assert page.model.get_item(row).details.quantity == Decimal("2.5")
    assert page.model.setData(page.model.index(row, 2), "MCB sửa", Qt.ItemDataRole.EditRole)
    assert page.model.get_item(row).details.name == "MCB sửa"
    assert page.model.get_item(row).status is ReviewStatus.PENDING
    qapp.processEvents()


def test_confirm_blocks_q3_then_succeeds_after_edit_and_confirms_q0(
    qapp, page, fixture_data
):
    expected, imported = fixture_data
    candidates = candidates_for(imported, expected, "A", "A")
    page.load_candidates(candidates)
    set_review_inputs(page)
    q3_row = row_for(page.model, "Q3")
    page.table.selectRow(q3_row)

    page.confirm_button.click()
    assert page.model.get_item(q3_row).status is ReviewStatus.PENDING
    assert "mã hàng" in page.message_label.text()
    assert "thông số" in page.message_label.text()

    page.model.setData(
        page.model.index(q3_row, 3), "DEMO-MCB-16", Qt.ItemDataRole.EditRole
    )
    page.model.setData(
        page.model.index(q3_row, 4), "1P 16A", Qt.ItemDataRole.EditRole
    )
    page.confirm_button.click()
    assert isinstance(page.model.get_item(q3_row), ConfirmedDevice)
    assert page.model.data(page.model.index(q3_row, 7)) == "CONFIRMED"

    q0_row = row_for(page.model, "Q0")
    page.table.selectRow(q0_row)
    page.confirm_button.click()
    assert isinstance(page.model.get_item(q0_row), ConfirmedDevice)
    assert "Đã xác nhận" in page.message_label.text()
    qapp.processEvents()


def test_comparison_cannot_be_confirmed(qapp, page, fixture_data):
    expected, imported = fixture_data
    candidates = candidates_for(imported, expected, "A_COMPARISON", "A")
    page.load_candidates(candidates)
    set_review_inputs(page)
    page.table.selectRow(0)

    page.confirm_button.click()

    assert page.model.get_item(0).status is ReviewStatus.PENDING
    assert "COMPARISON" in page.message_label.text()
    assert "đối chiếu" in page.message_label.text()


def test_exclude_requires_reason_then_marks_excluded(qapp, page, fixture_data):
    expected, imported = fixture_data
    candidates = candidates_for(imported, expected, "A", "A")
    page.load_candidates(candidates)
    page.reviewer_input.setText("Người kiểm tra")
    row = row_for(page.model, "Q1")
    page.table.selectRow(row)

    page.exclude_button.click()
    assert page.model.get_item(row).status is ReviewStatus.PENDING
    assert "Lý do" in page.message_label.text()

    page.reason_input.setText("Trùng lặp")
    page.exclude_button.click()
    excluded = page.model.get_item(row)
    assert isinstance(excluded, ExcludedDevice)
    assert excluded.reason == "Trùng lặp"
    assert page.model.data(page.model.index(row, 7)) == "EXCLUDED"
    assert "EXCLUDED: 1" in page.summary_label.text()
    qapp.processEvents()


def test_reset_confirmed_item_makes_columns_editable_again(
    qapp, page, fixture_data
):
    expected, imported = fixture_data
    candidates = candidates_for(imported, expected, "A", "A")
    page.load_candidates(candidates)
    set_review_inputs(page)
    row = row_for(page.model, "Q0")
    page.table.selectRow(row)
    page.confirm_button.click()
    assert page.model.get_item(row).status is ReviewStatus.CONFIRMED
    assert not page.model.flags(page.model.index(row, 2)) & Qt.ItemFlag.ItemIsEditable

    page.reset_button.click()

    assert page.model.get_item(row).status is ReviewStatus.PENDING
    assert page.model.flags(page.model.index(row, 2)) & Qt.ItemFlag.ItemIsEditable
    assert page.model.setData(
        page.model.index(row, 2), "MCCB sửa", Qt.ItemDataRole.EditRole
    )
    assert page.model.get_item(row).details.name == "MCCB sửa"
    assert "PENDING" in page.message_label.text()
    qapp.processEvents()


def test_main_window_integrates_review_page(qapp, fixture_data):
    expected, imported = fixture_data
    candidates = candidates_for(imported, expected, "A", "A")
    window = MainWindow()
    window.show()
    qapp.processEvents()

    window.load_candidates(candidates)
    qapp.processEvents()

    assert isinstance(window.centralWidget(), ReviewPage)
    assert window.review_page is window.centralWidget()
    assert window.review_page.model.rowCount() == 5
    assert "Tổng: 5" in window.review_page.summary_label.text()
    window.close()
