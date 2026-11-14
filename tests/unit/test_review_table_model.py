"""Protect review state transitions, editing rules, and confirmation gates."""

from dataclasses import replace
from decimal import Decimal

import pytest
from PySide6.QtCore import Qt

from panelbom.core.models import (
    CadEntityType,
    ConfirmedDevice,
    DeviceCandidate,
    DeviceDetails,
    DrawingRevision,
    ExcludedDevice,
    RawAttribute,
    ReviewStatus,
    SourceReference,
    SourceRole,
)
from panelbom.ui.review_table_model import (
    COLUMN_HEADERS,
    EDITABLE_COLUMNS,
    ReviewCounts,
    ReviewTableModel,
)

DRAWING = DrawingRevision("demo.dxf", "a" * 64)
pytestmark = pytest.mark.usefixtures("qapp")


def make_source(handle, tag, *, device="MCCB", poles="3P", rating="100A",
                code="DEMO-MCCB-100", unit="cái"):
    attributes = (
        RawAttribute("TAG", tag),
        RawAttribute("DEVICE", device),
        RawAttribute("POLES", poles),
        RawAttribute("RATING", rating),
        RawAttribute("CODE", code),
        RawAttribute("UNIT", unit),
    )
    return SourceReference(
        DRAWING, handle, CadEntityType.INSERT, "DEVICES", (10, 60, 0),
        attributes=attributes, block_name="DEMO_DEVICE",
    )


def make_candidate(handle="A1", tag="Q0", *, role=SourceRole.PRIMARY,
                   name="MCCB", product_code="DEMO-MCCB-100",
                   specification="3P 100A", unit="cái", quantity=Decimal("1"),
                   rating="100A", poles="3P", code="DEMO-MCCB-100"):
    source = make_source(
        handle, tag, device=name, poles=poles, rating=rating, code=code, unit=unit
    )
    details = DeviceDetails(name, product_code, specification, unit, quantity)
    return DeviceCandidate(f"A:{handle}", "A", source, role, details)


@pytest.fixture
def candidates():
    return (
        make_candidate("A1", "Q0"),
        make_candidate("A2", "Q1", name="MCB", product_code="DEMO-MCB-16",
                       specification="1P 16A", rating="16A", poles="1P",
                       code="DEMO-MCB-16"),
        make_candidate("A3", "Q3", name="MCB", product_code="", specification="",
                       rating="", poles="1P", code=""),
        make_candidate("A4", "Q0", role=SourceRole.COMPARISON),
    )


def test_table_shape_headers_and_evidence_are_read_only(candidates):
    model = ReviewTableModel(candidates)

    assert model.rowCount() == 4
    assert model.columnCount() == len(COLUMN_HEADERS) == 9
    assert [
        model.headerData(column, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole)
        for column in range(model.columnCount())
    ] == list(COLUMN_HEADERS)

    assert model.data(model.index(0, 0)) == "Q0"
    assert model.data(model.index(0, 1)) == "A1"
    assert model.data(model.index(0, 2)) == "MCCB"
    assert model.data(model.index(0, 3)) == "DEMO-MCCB-100"
    assert model.data(model.index(0, 4)) == "3P 100A"
    assert model.data(model.index(0, 5)) == "cái"
    assert model.data(model.index(0, 6)) == "1"
    assert model.data(model.index(0, 7)) == "PENDING"
    assert model.data(model.index(0, 8)) == "PRIMARY"
    assert model.data(model.index(3, 8)) == "COMPARISON"

    for column in (0, 1, 7, 8):
        flags = model.flags(model.index(0, column))
        assert not flags & Qt.ItemFlag.ItemIsEditable
    for column in EDITABLE_COLUMNS:
        flags = model.flags(model.index(0, column))
        assert flags & Qt.ItemFlag.ItemIsEditable


def test_set_data_edits_pending_details_and_quantity(candidates):
    model = ReviewTableModel(candidates)

    assert model.setData(model.index(0, 2), "  MCB  ", Qt.ItemDataRole.EditRole)
    assert model.setData(model.index(0, 3), " NEW-CODE ", Qt.ItemDataRole.EditRole)
    assert model.setData(model.index(0, 4), " 1P 20A ", Qt.ItemDataRole.EditRole)
    assert model.setData(model.index(0, 5), " bộ ", Qt.ItemDataRole.EditRole)
    assert model.setData(model.index(0, 6), "2.5", Qt.ItemDataRole.EditRole)

    item = model.get_item(0)
    assert item.status is ReviewStatus.PENDING
    assert item.details == DeviceDetails(
        "MCB", "NEW-CODE", "1P 20A", "bộ", Decimal("2.5")
    )
    assert model.data(model.index(0, 6)) == "2.5"


@pytest.mark.parametrize("raw", ["abc", "0", "-1", "", "NaN", "Infinity"])
def test_invalid_quantity_is_rejected_without_mutation(candidates, raw):
    model = ReviewTableModel(candidates)
    messages = []
    model.operationRejected.connect(messages.append)
    before = model.get_item(0).details

    assert not model.setData(model.index(0, 6), raw, Qt.ItemDataRole.EditRole)
    assert model.get_item(0).details == before
    assert model.data(model.index(0, 6)) == "1"
    assert messages and "số lượng" in messages[-1].lower()


@pytest.mark.parametrize("column", [0, 1, 7, 8])
def test_set_data_rejects_read_only_columns(candidates, column):
    model = ReviewTableModel(candidates)
    before = model.get_item(0)
    assert not model.setData(model.index(0, column), "changed", Qt.ItemDataRole.EditRole)
    assert model.get_item(0) == before


def test_confirm_success_changes_status_and_counts(candidates):
    model = ReviewTableModel(candidates)

    confirmed = model.confirm_item(0, " Người kiểm tra ", " 1 lần chèn trong A ")

    assert isinstance(confirmed, ConfirmedDevice)
    assert confirmed.reviewed_by == "Người kiểm tra"
    assert confirmed.quantity_evidence == "1 lần chèn trong A"
    assert model.get_item(0) is confirmed
    assert model.data(model.index(0, 7)) == "CONFIRMED"
    assert not model.flags(model.index(0, 2)) & Qt.ItemFlag.ItemIsEditable
    assert model.counts_by_status() == ReviewCounts(
        total=4, pending=3, confirmed=1, excluded=0, missing_fields=1
    )


def test_confirm_blocks_missing_fields_and_comparison(candidates):
    model = ReviewTableModel(candidates)

    with pytest.raises(ValueError, match="mã hàng"):
        model.confirm_item(2, "reviewer", "Q3 in A")
    assert model.get_item(2).status is ReviewStatus.PENDING

    with pytest.raises(ValueError, match="thông số"):
        model.confirm_item(2, "reviewer", "Q3 in A")

    with pytest.raises(ValueError, match="COMPARISON"):
        model.confirm_item(3, "reviewer", "Comparison Q0")
    assert model.get_item(3).status is ReviewStatus.PENDING


def test_confirm_requires_reviewer_and_quantity_evidence(candidates):
    model = ReviewTableModel(candidates)
    with pytest.raises(ValueError, match="Người rà soát"):
        model.confirm_item(0, " ", "1 lần chèn")
    with pytest.raises(ValueError, match="Căn cứ"):
        model.confirm_item(0, "reviewer", " ")


def test_confirm_rejects_non_pending_items(candidates):
    model = ReviewTableModel(candidates)
    model.confirm_item(0, "reviewer", "1 lần chèn")
    with pytest.raises(ValueError, match="PENDING"):
        model.confirm_item(0, "reviewer", "1 lần chèn")


def test_exclude_requires_reviewer_and_reason(candidates):
    model = ReviewTableModel(candidates)
    with pytest.raises(ValueError, match="Người rà soát"):
        model.exclude_item(0, " ", "Trùng lặp")
    with pytest.raises(ValueError, match="Lý do"):
        model.exclude_item(0, "reviewer", " ")
    assert model.get_item(0).status is ReviewStatus.PENDING


def test_exclude_marks_item_and_counts_only_pending_missing_fields(candidates):
    model = ReviewTableModel(candidates)

    excluded = model.exclude_item(2, "reviewer", "Không đủ dữ liệu")
    assert isinstance(excluded, ExcludedDevice)
    assert excluded.reason == "Không đủ dữ liệu"
    assert model.data(model.index(2, 7)) == "EXCLUDED"
    assert model.counts_by_status() == ReviewCounts(
        total=4, pending=3, confirmed=0, excluded=1, missing_fields=0
    )


def test_revise_confirmed_item_returns_to_pending(candidates):
    model = ReviewTableModel(candidates)
    confirmed = model.confirm_item(0, "reviewer", "1 lần chèn")
    new_details = replace(confirmed.candidate.details, name="Đã sửa")

    revised = model.revise_item(0, new_details)

    assert isinstance(revised, DeviceCandidate)
    assert revised.status is ReviewStatus.PENDING
    assert revised.details.name == "Đã sửa"
    assert revised.source is confirmed.candidate.source
    assert revised.candidate_id == confirmed.candidate.candidate_id
    assert model.data(model.index(0, 7)) == "PENDING"
    assert model.flags(model.index(0, 2)) & Qt.ItemFlag.ItemIsEditable


def test_reset_item_returns_confirmed_and_excluded_to_pending(candidates):
    model = ReviewTableModel(candidates)
    model.confirm_item(0, "reviewer", "1 lần chèn")
    pending = model.reset_item(0)
    assert pending.status is ReviewStatus.PENDING

    model.exclude_item(1, "reviewer", "Trùng lặp")
    pending = model.reset_item(1)
    assert pending.status is ReviewStatus.PENDING
    assert pending.details == candidates[1].details


def test_set_data_on_confirmed_item_is_rejected_until_reset(candidates):
    model = ReviewTableModel(candidates)
    model.confirm_item(0, "reviewer", "1 lần chèn")
    messages = []
    model.operationRejected.connect(messages.append)

    assert not model.setData(model.index(0, 2), "Đã sửa", Qt.ItemDataRole.EditRole)
    assert model.get_item(0).status is ReviewStatus.CONFIRMED
    assert messages and "PENDING" in messages[-1]


def test_get_item_rejects_invalid_row(candidates):
    model = ReviewTableModel(candidates)
    with pytest.raises(IndexError):
        model.get_item(-1)
    with pytest.raises(IndexError):
        model.get_item(99)


def test_set_items_replaces_snapshot_and_rejects_invalid_items(candidates):
    model = ReviewTableModel()
    model.set_items([candidates[1]])
    assert model.rowCount() == 1
    assert model.get_item(0) is candidates[1]

    with pytest.raises(TypeError, match="DeviceCandidate"):
        model.set_items([candidates[0], "invalid"])
    assert model.rowCount() == 1
