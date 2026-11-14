"""Protect BOM aggregation, Decimal provenance, conflicts, and finality gates."""

from decimal import Decimal

import pytest

from panelbom.core.bom_builder import BomBuildResult, BomLine, build_bom
from panelbom.core.models import (
    CadEntityType,
    DeviceCandidate,
    DeviceDetails,
    DrawingRevision,
    RawAttribute,
    SourceReference,
    SourceRole,
)

DRAWING = DrawingRevision("bom.dxf", "b" * 64)


def make_candidate(
    handle="A1",
    *,
    tag="Q1",
    panel_id="A",
    name="MCB",
    product_code="DEMO-MCB-16",
    specification="1P 16A",
    unit="cái",
    quantity="1",
    source_role=SourceRole.PRIMARY,
):
    source = SourceReference(
        DRAWING,
        handle,
        CadEntityType.INSERT,
        "DEMO_PRIMARY_A",
        (10, 60, 0),
        attributes=(RawAttribute("TAG", tag),),
        block_name="DEMO_DEVICE",
    )
    details = DeviceDetails(
        name, product_code, specification, unit, Decimal(quantity)
    )
    return DeviceCandidate(
        f"{panel_id}:{handle}", panel_id, source, source_role, details
    )


def confirmed(candidate):
    return candidate.confirm(
        reviewed_by="reviewer",
        quantity_evidence=f"one insertion {candidate.source.handle}",
    )


def excluded(candidate):
    return candidate.exclude(reviewed_by="reviewer", reason="not in scope")


def test_empty_input_is_final_with_no_lines():
    result = build_bom(())

    assert result.lines == ()
    assert result.total_items == 0
    assert result.total_quantity == Decimal("0")
    assert result.is_final is True
    assert result.pending_count == 0
    assert result.excluded_count == 0
    assert result.conflicts == ()


def test_single_confirmed_item_keeps_fields_and_source():
    item = confirmed(make_candidate(quantity="2"))

    result = build_bom([item])

    assert len(result.lines) == 1
    line = result.lines[0]
    assert line.panel_id == "A"
    assert line.name == "MCB"
    assert line.product_code == "DEMO-MCB-16"
    assert line.specification == "1P 16A"
    assert line.unit == "cái"
    assert line.quantity == Decimal("2")
    assert line.contributions == (item,)
    assert line.contributions[0].candidate.source is item.candidate.source
    assert result.total_items == 1
    assert result.total_quantity == Decimal("2")
    assert result.is_final is True


def test_identical_key_groups_and_sums_decimal_exactly():
    first = confirmed(make_candidate(handle="A1", tag="Q1", quantity="1.10"))
    second = confirmed(make_candidate(handle="A2", tag="Q2", quantity="2.20"))

    result = build_bom([first, second])

    assert len(result.lines) == 1
    line = result.lines[0]
    assert line.quantity == Decimal("3.30")
    assert line.contributions == (first, second)
    assert result.total_items == 2
    assert result.total_quantity == Decimal("3.30")


def test_first_seen_order_is_stable():
    later = confirmed(make_candidate(handle="A1", product_code="Z-CODE"))
    earlier = confirmed(make_candidate(handle="A2", product_code="A-CODE"))

    result = build_bom([later, earlier])

    assert [line.product_code for line in result.lines] == ["Z-CODE", "A-CODE"]


def test_each_aggregation_field_splits_lines():
    base = confirmed(make_candidate(handle="A1", tag="Q1"))
    variants = (
        confirmed(make_candidate(handle="A2", tag="Q2", panel_id="B")),
        confirmed(make_candidate(handle="A3", tag="Q3", product_code="C2")),
        confirmed(make_candidate(handle="A4", tag="Q4", specification="2P 20A")),
        confirmed(make_candidate(handle="A5", tag="Q5", unit="bộ")),
        confirmed(make_candidate(handle="A6", tag="Q6", name="MCCB")),
    )

    result = build_bom((base, *variants))

    assert len(result.lines) == 6
    assert result.total_items == 6
    assert all(line.quantity == Decimal("1") for line in result.lines)
    assert len(result.conflicts) == 1


def test_same_code_different_variants_splits_and_reports_conflict():
    first = confirmed(make_candidate(handle="A1", tag="Q1"))
    second = confirmed(
        make_candidate(handle="A2", tag="Q2", specification="2P 20A")
    )
    third = confirmed(make_candidate(handle="A3", tag="Q3", unit="bộ"))

    result = build_bom([first, second, third])

    assert len(result.lines) == 3
    assert result.is_final is True
    assert len(result.conflicts) == 1
    conflict = result.conflicts[0]
    assert "DEMO-MCB-16" in conflict
    assert "A1" in conflict and "A2" in conflict and "A3" in conflict
    assert "3 variants" in conflict


def test_same_code_in_different_panels_is_not_a_conflict():
    panel_a = confirmed(make_candidate(handle="A1", panel_id="A"))
    panel_b = confirmed(make_candidate(handle="B1", panel_id="B"))

    result = build_bom([panel_a, panel_b])

    assert len(result.lines) == 2
    assert result.conflicts == ()


def test_pending_and_excluded_do_not_contribute_but_block_finality():
    in_bom = confirmed(
        make_candidate(handle="A1", tag="Q1", product_code="CONFIRMED")
    )
    pending = make_candidate(
        handle="A2", tag="Q2", product_code="PENDING"
    )
    ignored = excluded(
        make_candidate(handle="A3", tag="Q3", product_code="EXCLUDED")
    )

    result = build_bom([in_bom, pending, ignored])

    assert [line.product_code for line in result.lines] == ["CONFIRMED"]
    assert result.pending_count == 1
    assert result.excluded_count == 1
    assert result.is_final is False
    assert result.total_items == 1


def test_without_pending_items_bom_is_final_and_excluded_are_counted():
    in_bom = confirmed(make_candidate(handle="A1", product_code="CONFIRMED"))
    ignored = excluded(make_candidate(handle="A2", product_code="EXCLUDED"))

    result = build_bom([in_bom, ignored])
    only_excluded = build_bom([ignored])

    assert result.is_final is True
    assert result.pending_count == 0
    assert result.excluded_count == 1
    assert result.total_items == 1
    assert only_excluded.lines == ()
    assert only_excluded.total_items == 0
    assert only_excluded.is_final is True
    assert only_excluded.excluded_count == 1


def test_panel_filter_limits_lines_and_counts():
    a_confirmed = confirmed(
        make_candidate(handle="A1", panel_id="A", product_code="PANEL-A")
    )
    a_pending = make_candidate(
        handle="A2", panel_id="A", product_code="PENDING-A"
    )
    b_confirmed = confirmed(
        make_candidate(handle="B1", panel_id="B", product_code="PANEL-B")
    )
    b_excluded = excluded(
        make_candidate(handle="B2", panel_id="B", product_code="EXCLUDED-B")
    )
    items = [a_confirmed, a_pending, b_confirmed, b_excluded]

    only_a = build_bom(items, panel_id="A")
    only_b = build_bom(items, panel_id="B")
    all_panels = build_bom(items)

    assert [line.panel_id for line in only_a.lines] == ["A"]
    assert only_a.pending_count == 1
    assert only_a.excluded_count == 0
    assert only_a.is_final is False
    assert [line.panel_id for line in only_b.lines] == ["B"]
    assert only_b.pending_count == 0
    assert only_b.excluded_count == 1
    assert only_b.is_final is True
    assert len(all_panels.lines) == 2
    assert all_panels.pending_count == 1
    assert all_panels.excluded_count == 1
    assert all_panels.is_final is False


def test_total_items_counts_contributions_not_decimal_quantity():
    item = confirmed(make_candidate(quantity="2.5"))

    result = build_bom([item])

    assert result.total_items == 1
    assert result.total_quantity == Decimal("2.5")
    assert result.lines[0].quantity == Decimal("2.5")


def test_build_bom_rejects_invalid_item_and_filter_types():
    with pytest.raises(TypeError, match="review items"):
        build_bom("not a collection")
    with pytest.raises(TypeError, match="DeviceCandidate"):
        build_bom([object()])
    with pytest.raises(TypeError, match="panel_id"):
        build_bom((), panel_id=1)
    with pytest.raises(ValueError, match="panel_id"):
        build_bom((), panel_id=" ")


def test_bom_line_requires_matching_quantity_and_contributions():
    item = confirmed(make_candidate())
    common = {
        "panel_id": "A",
        "name": "MCB",
        "product_code": "DEMO-MCB-16",
        "specification": "1P 16A",
        "unit": "cái",
    }

    with pytest.raises(ValueError, match="quantity"):
        BomLine(
            **common,
            quantity=Decimal("99"),
            contributions=(item,),
        )
    with pytest.raises(ValueError, match="contributions"):
        BomLine(
            **common,
            quantity=Decimal("1"),
            contributions=(),
        )
    with pytest.raises(ValueError, match="panel_id"):
        BomLine(
            **{**common, "panel_id": "B"},
            quantity=Decimal("1"),
            contributions=(item,),
        )


def test_bom_build_result_rejects_inconsistent_counts_and_finality():
    with pytest.raises(ValueError, match="total_items"):
        BomBuildResult(
            lines=(),
            total_items=1,
            is_final=True,
            pending_count=0,
            excluded_count=0,
            conflicts=(),
        )
    with pytest.raises(ValueError, match="is_final"):
        BomBuildResult(
            lines=(),
            total_items=0,
            is_final=False,
            pending_count=0,
            excluded_count=0,
            conflicts=(),
        )


def test_core_package_exports_bom_api():
    from panelbom.core import BomBuildResult as ExportedResult
    from panelbom.core import BomLine as ExportedLine
    from panelbom.core import build_bom as exported_build

    assert ExportedResult is BomBuildResult
    assert ExportedLine is BomLine
    assert exported_build is build_bom
