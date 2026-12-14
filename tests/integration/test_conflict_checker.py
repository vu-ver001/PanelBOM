"""Tích hợp conflict_checker với DXF fixture, ReviewTableModel và xuất Excel.

Chạy offscreen do dùng ReviewTableModel (PySide6).
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from panelbom.core.bom_builder import build_bom
from panelbom.core.candidate_extractor import extract_candidates
from panelbom.core.conflict_checker import (
    ConflictKind,
    build_verified_bom,
    check_conflicts,
)
from panelbom.core.dxf_reader import read_dxf
from panelbom.core.excel_exporter import export_bom_to_excel
from panelbom.core.models import SourceRole
from panelbom.core.region_filter import PanelRegion, Rectangle, select_region
from panelbom.ui.review_table_model import ReviewTableModel

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests/fixtures/dxf/synthetic_panel_v1.dxf"
EXPECTED = ROOT / "tests/fixtures/expected/synthetic_panel_v1.json"

pytestmark = pytest.mark.usefixtures("qapp")


def _load_fixture():
    return json.loads(EXPECTED.read_text(encoding="utf-8")), read_dxf(FIXTURE)


def _candidates_for(imported, expected, region_id, panel_id, role):
    row = next(item for item in expected["regions"] if item["id"] == region_id)
    region = PanelRegion(
        row["id"],
        panel_id,
        imported.drawing,
        Rectangle(*row["bounds"]),
        SourceRole(role),
        (row["layer"],),
    )
    return extract_candidates(select_region(imported, region)).candidates


def _tag_of(candidate):
    attributes = {item.tag: item.text for item in candidate.source.attributes}
    return attributes["TAG"]


def _review_items(model):
    return tuple(model.get_item(row) for row in range(model.rowCount()))


def _find_row(model, panel_id, tag):
    for row in range(model.rowCount()):
        item = model.get_item(row)
        if not hasattr(item, "panel_id"):
            continue
        if item.panel_id != panel_id:
            continue
        attributes = {a.tag: a.text for a in item.source.attributes}
        if attributes.get("TAG") == tag:
            return row
    raise AssertionError(f"Không tìm thấy review row TAG={tag!r} panel={panel_id!r}")


def test_integration_duplicate_source_resolved_and_verified_bom(tmp_path):
    expected, imported = _load_fixture()

    # Vùng A (PRIMARY): Q0, Q1, Q2, Q3, B0.
    primary_a = _candidates_for(imported, expected, "A", "A", "primary")
    # Vùng chồng biên lấy trùng B0 (cùng source_key, tủ khác để tránh DUPLICATE_TAG).
    overlap_region = PanelRegion(
        "overlap",
        "A_OVERLAP",
        imported.drawing,
        Rectangle(0, 19.5, 0.5, 20.5),
        SourceRole.PRIMARY,
        ("DEMO_PRIMARY_A",),
    )
    overlap_b0 = extract_candidates(select_region(imported, overlap_region)).candidates
    overlap_b0 = [c for c in overlap_b0 if _tag_of(c) == "B0"]
    assert len(overlap_b0) == 1, [(_tag_of(c), c.source.handle) for c in overlap_b0]

    # Vùng A_COMPARISON (COMPARISON): Q0, không được cộng tăng số lượng BOM.
    comparison_a = _candidates_for(imported, expected, "A_COMPARISON", "A", "comparison")
    assert len(comparison_a) == 1
    assert comparison_a[0].source_role is SourceRole.COMPARISON

    items = list(primary_a) + list(overlap_b0)
    model = ReviewTableModel(items)

    # Xác nhận Q0, Q1, Q2, B0 ở tủ A; loại trừ Q3 (thiếu thông tin) và B0 trùng nguồn.
    for tag in ("Q0", "Q1", "Q2", "B0"):
        model.confirm_item(_find_row(model, "A", tag), "reviewer", f"{tag} confirmed")
    model.exclude_item(_find_row(model, "A", "Q3"), "reviewer", "Q3 lacks product code")
    model.exclude_item(
        _find_row(model, "A_OVERLAP", "B0"), "reviewer", "overlapping duplicate source"
    )

    review_items = _review_items(model)
    report = check_conflicts(review_items, comparison_items=comparison_a)

    # Sau khi loại trừ bản ghi trùng, không còn DUPLICATE_SOURCE.
    assert not any(
        f.kind is ConflictKind.DUPLICATE_SOURCE for f in report.findings
    ), [f.message for f in report.findings]
    assert report.pending_count == 0
    assert report.can_finalize is True

    # build_verified_bom thành công; COMPARISON không cộng tăng số lượng.
    result = build_verified_bom(
        review_items, comparison_items=comparison_a
    )
    assert result.is_final is True
    quantities = {line.product_code: line.quantity for line in result.lines}
    assert quantities == {
        "DEMO-MCCB-100": Decimal("1"),
        "DEMO-MCB-16": Decimal("2"),
        "DEMO-MCCB-50": Decimal("1"),
    }
    assert result.total_quantity == Decimal("4")  # Q0 comparison không cộng thêm

    # Xuất Excel require_final=True với báo cáo sạch thành công, không tạo file rác khi chặn.
    output = tmp_path / "bom-verified.xlsx"
    export_result = export_bom_to_excel(
        result,
        output,
        drawing_info=imported.drawing,
        require_final=True,
        conflict_report=report,
    )
    assert export_result.is_final is True
    assert output.exists()
    assert export_result.lines_exported == 3


def test_integration_same_tag_different_panels_is_not_duplicate_tag():
    expected, imported = _load_fixture()

    # Tủ A và tủ B cùng có TAG Q1, không phải DUPLICATE_TAG.
    primary_a = _candidates_for(imported, expected, "A", "A", "primary")
    primary_b = _candidates_for(imported, expected, "B", "B", "primary")

    model = ReviewTableModel(list(primary_a) + list(primary_b))
    model.confirm_item(_find_row(model, "A", "Q1"), "reviewer", "Q1 in panel A")
    model.confirm_item(_find_row(model, "B", "Q1"), "reviewer", "Q1 in panel B")

    review_items = _review_items(model)
    report = check_conflicts(review_items)

    assert not any(f.kind is ConflictKind.DUPLICATE_TAG for f in report.findings)
    assert report.has_blockers is False

    result = build_bom(review_items)
    quantities = {line.product_code: line.quantity for line in result.lines}
    assert quantities == {
        "DEMO-MCB-16": Decimal("1"),  # Q1 ở tủ B, mã DEMO-MCB-20
        "DEMO-MCB-20": Decimal("1"),
    }
