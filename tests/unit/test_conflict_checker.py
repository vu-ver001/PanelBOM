"""Kiểm tra module conflict_checker: mâu thuẫn, đếm trùng, đối soát, chặn chốt BOM.

Toàn bộ kiểm thử không phụ thuộc Qt/PySide6.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from panelbom.core.bom_builder import BomBuildResult
from panelbom.core.catalog_io import Catalog, CatalogItem, normalize_unit
from panelbom.core.conflict_checker import (
    ConflictBlockingError,
    ConflictFinding,
    ConflictKind,
    ConflictReport,
    ConflictSeverity,
    ReconciliationStatus,
    build_verified_bom,
    check_conflicts,
)
from panelbom.core.models import (
    CadEntityType,
    DeviceCandidate,
    DeviceDetails,
    DrawingRevision,
    RawAttribute,
    SourceReference,
    SourceRole,
)

DRAWING = DrawingRevision("conflict.dxf", "a" * 64)
DRAWING_B = DrawingRevision("conflict_b.dxf", "b" * 64)

CATALOG = Catalog(
    items=(
        CatalogItem(
            part_no="DEMO-MCB-16",
            name="Aptomat MCB 1P 16A",
            specification="1P, 16A, 6kA",
            base_unit="PCS",
        ),
        CatalogItem(
            part_no="DEMO-MCCB-100",
            name="Aptomat MCCB 3P 100A",
            specification="3P, 100A, 25kA",
            base_unit="PCS",
        ),
    ),
    source_path=Path("catalog.csv"),
    source_sha256="c" * 64,
)


def make_source(
    handle,
    *,
    position=(0.0, 0.0, 0.0),
    layer="L1",
    drawing=DRAWING,
    entity_type=CadEntityType.INSERT,
    block_name="DEMO_DEVICE",
    raw_text="",
    attributes=(),
):
    return SourceReference(
        drawing,
        handle,
        entity_type,
        layer,
        position,
        attributes=attributes,
        block_name=block_name,
        raw_text=raw_text,
    )


def make_candidate(
    handle="A1",
    *,
    panel_id="A",
    tag="Q1",
    source_role=SourceRole.PRIMARY,
    name="MCB",
    product_code="DEMO-MCB-16",
    specification="1P 16A",
    unit="cái",
    quantity="1",
    position=(0.0, 0.0, 0.0),
    block_name="DEMO_DEVICE",
    raw_text="",
    layer="L1",
    drawing=DRAWING,
):
    source = make_source(
        handle,
        position=position,
        layer=layer,
        drawing=drawing,
        block_name=block_name,
        raw_text=raw_text,
        attributes=(RawAttribute("TAG", tag),) if tag else (),
    )
    details = DeviceDetails(
        name=name,
        product_code=product_code,
        specification=specification,
        unit=unit,
        quantity=Decimal(quantity) if quantity is not None else None,
    )
    return DeviceCandidate(
        f"{panel_id}:{handle}", panel_id, source, source_role, details
    )


def confirmed(candidate, reviewer="reviewer", evidence="evidence"):
    return candidate.confirm(reviewed_by=reviewer, quantity_evidence=evidence)


def excluded(candidate, reviewer="reviewer", reason="reason"):
    return candidate.exclude(reviewed_by=reviewer, reason=reason)


def finding_by_kind(report: ConflictReport, kind: ConflictKind) -> ConflictFinding | None:
    for finding in report.findings:
        if finding.kind is kind:
            return finding
    return None


# ---------------------------------------------------------------------------
# Nhóm 1: DUPLICATE_SOURCE (bao gồm vùng chồng biên)
# ---------------------------------------------------------------------------

def test_duplicate_source_same_key_is_blocker():
    first = make_candidate(handle="A1", position=(10, 60, 0))
    second = make_candidate(handle="A1", panel_id="B", position=(10, 60, 0))
    report = check_conflicts([first, second])

    finding = finding_by_kind(report, ConflictKind.DUPLICATE_SOURCE)
    assert finding is not None
    assert finding.severity is ConflictSeverity.BLOCKER
    assert report.has_blockers is True
    assert report.can_finalize is False


def test_duplicate_source_resolved_by_exclusion():
    first = make_candidate(handle="A1", position=(10, 60, 0))
    second = make_candidate(handle="A1", panel_id="B", position=(10, 60, 0))
    report = check_conflicts([first, excluded(second)])

    assert finding_by_kind(report, ConflictKind.DUPLICATE_SOURCE) is None
    assert report.has_blockers is False
    assert report.excluded_count == 1


def test_no_duplicate_source_when_distinct_keys():
    first = make_candidate(handle="A1", tag="Q1", position=(10, 60, 0), block_name="BLOCK_A")
    second = make_candidate(handle="A2", tag="Q2", position=(20, 70, 0), block_name="BLOCK_B")
    report = check_conflicts([first, second])

    assert finding_by_kind(report, ConflictKind.DUPLICATE_SOURCE) is None
    assert finding_by_kind(report, ConflictKind.OVERLAP_DUPLICATE) is None
    assert report.has_blockers is False


# ---------------------------------------------------------------------------
# Nhóm 2: OVERLAP_DUPLICATE (chồng tọa độ block)
# ---------------------------------------------------------------------------

def test_overlap_duplicate_same_position_is_blocker():
    first = make_candidate(handle="A1", position=(35, 60, 0), block_name="DEMO_DEVICE")
    second = make_candidate(handle="A2", position=(35, 60, 0), block_name="DEMO_DEVICE")
    report = check_conflicts([first, second])

    finding = finding_by_kind(report, ConflictKind.OVERLAP_DUPLICATE)
    assert finding is not None
    assert finding.severity is ConflictSeverity.BLOCKER
    assert report.has_blockers is True


def test_same_block_different_position_is_not_overlap():
    first = make_candidate(handle="A1", tag="Q1", position=(35, 60, 0), block_name="DEMO_DEVICE")
    second = make_candidate(handle="A2", tag="Q2", position=(60, 60, 0), block_name="DEMO_DEVICE")
    report = check_conflicts([first, second], position_tolerance=1e-3)

    assert finding_by_kind(report, ConflictKind.OVERLAP_DUPLICATE) is None
    assert report.has_blockers is False


def test_overlap_within_tolerance_is_blocker():
    first = make_candidate(handle="A1", position=(35, 60, 0), block_name="DEMO_DEVICE")
    second = make_candidate(handle="A2", position=(35, 60, 0.0005), block_name="DEMO_DEVICE")
    report = check_conflicts([first, second], position_tolerance=1e-3)

    assert finding_by_kind(report, ConflictKind.OVERLAP_DUPLICATE) is not None


# ---------------------------------------------------------------------------
# Nhóm 3: DUPLICATE_TAG
# ---------------------------------------------------------------------------

def test_duplicate_tag_same_panel_primary_is_blocker():
    first = make_candidate(handle="A1", tag="Q1", position=(10, 60, 0))
    second = make_candidate(handle="A2", tag="Q1", position=(35, 60, 0))
    report = check_conflicts([confirmed(first), confirmed(second)])

    finding = finding_by_kind(report, ConflictKind.DUPLICATE_TAG)
    assert finding is not None
    assert finding.severity is ConflictSeverity.BLOCKER
    assert finding.tag == "Q1"


def test_duplicate_tag_different_panels_is_not_conflict():
    panel_a = make_candidate(handle="A1", tag="Q1", panel_id="A", position=(10, 60, 0))
    panel_b = make_candidate(handle="B1", tag="Q1", panel_id="B", position=(10, 60, 0))
    report = check_conflicts([confirmed(panel_a), confirmed(panel_b)])

    assert finding_by_kind(report, ConflictKind.DUPLICATE_TAG) is None
    assert report.has_blockers is False


def test_duplicate_tag_primary_vs_comparison_is_not_conflict():
    primary = make_candidate(handle="A1", tag="Q0", source_role=SourceRole.PRIMARY)
    comparison = make_candidate(
        handle="C1", tag="Q0", source_role=SourceRole.COMPARISON
    )
    report = check_conflicts([confirmed(primary), comparison])

    assert finding_by_kind(report, ConflictKind.DUPLICATE_TAG) is None
    assert report.has_blockers is False


# ---------------------------------------------------------------------------
# Nhóm 4: PRODUCT_CODE_CONFLICT
# ---------------------------------------------------------------------------

def test_product_code_conflict_same_code_different_spec():
    first = make_candidate(handle="A1", product_code="DEMO-MCB-16", specification="1P 16A")
    second = make_candidate(handle="A2", product_code="DEMO-MCB-16", specification="2P 20A")
    report = check_conflicts([confirmed(first), confirmed(second)])

    finding = finding_by_kind(report, ConflictKind.PRODUCT_CODE_CONFLICT)
    assert finding is not None
    assert finding.severity is ConflictSeverity.BLOCKER
    assert finding.product_code == "DEMO-MCB-16"


def test_same_product_code_same_details_is_not_conflict():
    first = make_candidate(handle="A1", tag="Q1", position=(10, 60, 0), product_code="DEMO-MCB-16", specification="1P 16A")
    second = make_candidate(handle="A2", tag="Q2", position=(35, 60, 0), product_code="DEMO-MCB-16", specification="1P 16A")
    report = check_conflicts([confirmed(first), confirmed(second)])

    assert finding_by_kind(report, ConflictKind.PRODUCT_CODE_CONFLICT) is None
    assert report.has_blockers is False


def test_product_code_conflict_different_panels_is_not_conflict():
    panel_a = make_candidate(handle="A1", product_code="DEMO-MCB-16", panel_id="A")
    panel_b = make_candidate(handle="B1", product_code="DEMO-MCB-16", panel_id="B")
    report = check_conflicts([confirmed(panel_a), confirmed(panel_b)])

    assert finding_by_kind(report, ConflictKind.PRODUCT_CODE_CONFLICT) is None
    assert report.has_blockers is False


# ---------------------------------------------------------------------------
# Nhóm 5: CATALOG_MISMATCH
# ---------------------------------------------------------------------------

def test_catalog_mismatch_unit_is_blocker():
    item = make_candidate(handle="A1", unit="m")  # catalog yêu cầu PCS
    report = check_conflicts([confirmed(item)], catalog=CATALOG)

    finding = finding_by_kind(report, ConflictKind.CATALOG_MISMATCH)
    assert finding is not None
    assert finding.severity is ConflictSeverity.BLOCKER


def test_equivalent_unit_is_not_catalog_mismatch():
    item = make_candidate(
        handle="A1",
        unit="cái",
        specification="1P, 16A, 6kA",  # giống catalog để chỉ kiểm tra đơn vị
    )
    report = check_conflicts([confirmed(item)], catalog=CATALOG)

    assert finding_by_kind(report, ConflictKind.CATALOG_MISMATCH) is None
    assert report.has_blockers is False


def test_catalog_mismatch_specification_is_blocker():
    item = make_candidate(
        handle="A1", specification="2P 20A"  # catalog: "1P, 16A, 6kA"
    )
    report = check_conflicts([confirmed(item)], catalog=CATALOG)

    assert finding_by_kind(report, ConflictKind.CATALOG_MISMATCH) is not None


def test_catalog_unknown_code_is_not_mismatch():
    item = make_candidate(handle="A1", product_code="UNKNOWN-CODE", unit="m")
    report = check_conflicts([confirmed(item)], catalog=CATALOG)

    assert finding_by_kind(report, ConflictKind.CATALOG_MISMATCH) is None


def test_no_catalog_means_no_catalog_mismatch():
    item = make_candidate(handle="A1", unit="m")
    report = check_conflicts([confirmed(item)], catalog=None)

    assert finding_by_kind(report, ConflictKind.CATALOG_MISMATCH) is None


# ---------------------------------------------------------------------------
# Nhóm 6: Đối soát PRIMARY vs COMPARISON
# ---------------------------------------------------------------------------

def test_comparison_match_does_not_block_and_does_not_increase_qty():
    primary = confirmed(make_candidate(handle="A1", quantity="2"))
    comparison = make_candidate(handle="C1", source_role=SourceRole.COMPARISON, quantity="2")
    report = check_conflicts([primary], comparison_items=[comparison])

    row = next(
        (r for r in report.reconciliations if r.product_code == "DEMO-MCB-16"),
        None,
    )
    assert row is not None
    assert row.status is ReconciliationStatus.MATCH
    assert row.primary_confirmed_qty == Decimal("2")
    assert row.comparison_qty == Decimal("2")
    assert report.pending_count == 0  # COMPARISON không tăng pending_count
    assert report.has_blockers is False


def test_comparison_mismatch_is_blocker():
    primary = confirmed(make_candidate(handle="A1", quantity="1"))
    comparison = make_candidate(handle="C1", source_role=SourceRole.COMPARISON, quantity="3")
    report = check_conflicts([primary], comparison_items=[comparison])

    finding = finding_by_kind(report, ConflictKind.COMPARISON_MISMATCH)
    assert finding is not None
    assert finding.severity is ConflictSeverity.BLOCKER
    row = next(r for r in report.reconciliations if r.product_code == "DEMO-MCB-16")
    assert row.status is ReconciliationStatus.MISMATCH


def test_comparison_missing_in_primary_is_blocker():
    comparison = make_candidate(handle="C1", source_role=SourceRole.COMPARISON, quantity="1")
    report = check_conflicts([], comparison_items=[comparison])

    finding = finding_by_kind(report, ConflictKind.COMPARISON_MISMATCH)
    assert finding is not None
    row = next(r for r in report.reconciliations if r.product_code == "DEMO-MCB-16")
    assert row.status is ReconciliationStatus.MISSING_IN_PRIMARY


def test_comparison_primary_only_is_not_blocker():
    primary = confirmed(make_candidate(handle="A1", quantity="1"))
    report = check_conflicts([primary])

    row = next(r for r in report.reconciliations if r.product_code == "DEMO-MCB-16")
    assert row.status is ReconciliationStatus.PRIMARY_ONLY
    assert report.has_blockers is False


def test_comparison_unquantified_is_warning_not_blocker():
    primary = confirmed(make_candidate(handle="A1", quantity="1"))
    comparison = make_candidate(
        handle="C1", source_role=SourceRole.COMPARISON, quantity=None
    )
    report = check_conflicts([primary], comparison_items=[comparison])

    finding = finding_by_kind(report, ConflictKind.UNQUANTIFIED_COMPARISON)
    assert finding is not None
    assert finding.severity is ConflictSeverity.WARNING
    assert report.warning_count == 1
    assert report.has_blockers is False


def test_comparison_mismatch_can_be_warning_when_not_blocking():
    primary = confirmed(make_candidate(handle="A1", quantity="1"))
    comparison = make_candidate(handle="C1", source_role=SourceRole.COMPARISON, quantity="3")
    report = check_conflicts(
        [primary], comparison_items=[comparison], comparison_mismatch_blocks=False
    )

    finding = finding_by_kind(report, ConflictKind.COMPARISON_MISMATCH)
    assert finding is not None
    assert finding.severity is ConflictSeverity.WARNING
    assert report.has_blockers is False


# ---------------------------------------------------------------------------
# build_verified_bom
# ---------------------------------------------------------------------------

def test_build_verified_bom_success_when_clean():
    item = confirmed(make_candidate(handle="A1", quantity="2"))
    result = build_verified_bom([item])

    assert isinstance(result, BomBuildResult)
    assert result.is_final is True
    assert result.total_items == 1
    assert result.lines[0].quantity == Decimal("2")


def test_build_verified_bom_blocks_on_conflict():
    first = make_candidate(handle="A1", position=(10, 60, 0))
    second = make_candidate(handle="A1", position=(10, 60, 0))
    with pytest.raises(ConflictBlockingError) as exc_info:
        build_verified_bom([first, second])

    assert exc_info.value.report is not None
    assert exc_info.value.report.has_blockers is True


def test_build_verified_bom_blocks_on_pending():
    pending = make_candidate(handle="A1")  # PENDING, quantity None? no, quantity default "1" but status PENDING
    with pytest.raises(ConflictBlockingError):
        build_verified_bom([pending])


def test_build_verified_bom_excludes_comparison_candidates():
    primary = confirmed(make_candidate(handle="A1", quantity="2"))
    comparison = make_candidate(handle="C1", source_role=SourceRole.COMPARISON, quantity="2")
    report = check_conflicts([primary], comparison_items=[comparison])
    assert report.can_finalize is True

    result = build_verified_bom([primary], comparison_items=[comparison])
    assert result.is_final is True
    assert result.total_items == 1
    assert result.lines[0].quantity == Decimal("2")  # không cộng 2 từ COMPARISON


def test_comparison_inside_items_triggers_mismatch_and_blocks():
    primary = confirmed(make_candidate(handle="A1", quantity="1"))
    comparison = make_candidate(handle="C1", source_role=SourceRole.COMPARISON, quantity="3")

    report = check_conflicts([primary, comparison])

    assert finding_by_kind(report, ConflictKind.COMPARISON_MISMATCH) is not None
    with pytest.raises(ConflictBlockingError):
        build_verified_bom([primary, comparison])


def test_build_verified_bom_accepts_generator_with_comparison():
    primary = confirmed(make_candidate(handle="A1", quantity="2"))
    comparison = make_candidate(handle="C1", source_role=SourceRole.COMPARISON, quantity="2")

    result = build_verified_bom(item for item in (primary, comparison))

    assert result.is_final is True
    assert result.total_items == 1
    assert result.lines[0].quantity == Decimal("2")


def test_comparison_multiple_items_one_missing_quantity_stays_unquantified():
    primary = confirmed(make_candidate(handle="A1", quantity="1"))
    comp_none = make_candidate(handle="C1", source_role=SourceRole.COMPARISON, quantity=None)
    comp_one = make_candidate(handle="C2", source_role=SourceRole.COMPARISON, quantity="1")

    report = check_conflicts([primary], comparison_items=[comp_none, comp_one])

    assert finding_by_kind(report, ConflictKind.UNQUANTIFIED_COMPARISON) is not None


def test_catalog_spec_punctuation_only_difference_is_not_mismatch():
    item = make_candidate(handle="A1", unit="cái", specification="1P 16A 6kA")

    report = check_conflicts([confirmed(item)], catalog=CATALOG)

    assert finding_by_kind(report, ConflictKind.CATALOG_MISMATCH) is None


def test_blank_product_code_does_not_create_empty_reconciliation_row():
    pending_no_code = make_candidate(handle="A1", product_code="", specification="")

    report = check_conflicts([pending_no_code])

    assert report.reconciliations == ()


# ---------------------------------------------------------------------------
# Immutable & validation
# ---------------------------------------------------------------------------

def test_conflict_finding_is_frozen():
    finding = ConflictFinding(
        kind=ConflictKind.DUPLICATE_TAG,
        severity=ConflictSeverity.BLOCKER,
        panel_id="A",
        message="x",
        candidate_ids=("a",),
        handles=("h",),
    )
    with pytest.raises(Exception):
        finding.message = "y"


def test_conflict_report_is_frozen():
    report = ConflictReport(
        findings=(),
        reconciliations=(),
        pending_count=0,
        confirmed_count=0,
        excluded_count=0,
    )
    with pytest.raises(Exception):
        report.pending_count = 1


def test_position_tolerance_negative_rejected():
    with pytest.raises(ValueError, match="không âm"):
        check_conflicts([], position_tolerance=-0.1)


def test_position_tolerance_nonfinite_rejected():
    with pytest.raises(ValueError, match="hữu hạn"):
        check_conflicts([], position_tolerance=float("inf"))


def test_panel_id_blank_rejected():
    with pytest.raises(ValueError, match="không rỗng"):
        check_conflicts([], panel_id=" ")


def test_items_must_not_be_text():
    with pytest.raises(TypeError, match="không phải văn bản"):
        check_conflicts("not items")


def test_comparison_items_must_not_be_text():
    with pytest.raises(TypeError, match="không phải văn bản"):
        check_conflicts([], comparison_items="not items")


def test_invalid_item_type_rejected():
    with pytest.raises(TypeError, match="DeviceCandidate"):
        check_conflicts([object()])  # type: ignore[list-item]


def test_catalog_must_be_catalog_or_none():
    with pytest.raises(TypeError, match="Catalog"):
        check_conflicts([], catalog="not a catalog")  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Không phụ thuộc Qt
# ---------------------------------------------------------------------------

def test_conflict_checker_has_no_qt_import():
    import sys

    qt_modules = {name for name in sys.modules if name.startswith("PySide6")}
    import panelbom.core.conflict_checker as module  # noqa: F401

    qt_modules_after = {name for name in sys.modules if name.startswith("PySide6")}
    assert qt_modules == qt_modules_after


def test_core_package_exports_conflict_api():
    from panelbom.core import (
        ConflictBlockingError as ExportedError,
    )
    from panelbom.core import (
        ConflictReport as ExportedReport,
    )
    from panelbom.core import (
        build_verified_bom as exported_build,
    )
    from panelbom.core import (
        check_conflicts as exported_check,
    )
    from panelbom.core import (
        normalize_unit as exported_normalize,
    )

    assert ExportedError is ConflictBlockingError
    assert ExportedReport is ConflictReport
    assert exported_check is check_conflicts
    assert exported_build is build_verified_bom
    assert exported_normalize is normalize_unit
