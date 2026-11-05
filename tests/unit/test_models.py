"""Protect source traceability and review gates before DXF integration."""

from dataclasses import FrozenInstanceError, replace
from decimal import Decimal

import pytest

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


@pytest.fixture
def source():
    return SourceReference(
        drawing=DrawingRevision("synthetic.dxf", "a" * 64),
        handle="a1", entity_type=CadEntityType.INSERT, layer="DEMO_PRIMARY_A",
        position=(10, 60, 0), block_name="DEMO_DEVICE",
        attributes=(RawAttribute("CODE", "DEMO-MCB-16"),),
    )


@pytest.fixture
def candidate(source):
    return DeviceCandidate(
        candidate_id="candidate-1", panel_id="A", source=source,
        source_role=SourceRole.PRIMARY,
        details=DeviceDetails("MCB", "DEMO-MCB-16", "1P 16A", "cái", Decimal("1")),
    )


def test_source_identity_distinguishes_revisions_and_insertions(source):
    assert source.handle == "A1"
    assert source.source_key != replace(
        source, drawing=DrawingRevision("synthetic.dxf", "b" * 64)
    ).source_key
    assert source.source_key != replace(source, insertion_path=("parent-1",)).source_key
    assert replace(source, insertion_path=("parent-1",)).source_key != replace(
        source, insertion_path=("parent-2",)
    ).source_key
    assert source.source_key == replace(
        source, drawing=DrawingRevision("renamed.dxf", "A" * 64)
    ).source_key


def test_raw_evidence_survives_external_collection_edits(source):
    attributes = [RawAttribute("CODE", ""), RawAttribute("CODE", "  nguyên văn  ")]
    point = [1, 2, 3]
    occurrence = replace(source, attributes=attributes, position=point)
    attributes.clear()
    point[0] = 99
    assert occurrence.position == (1, 2, 3)
    assert occurrence.attributes == (
        RawAttribute("CODE", ""), RawAttribute("CODE", "  nguyên văn  ")
    )
    with pytest.raises(FrozenInstanceError):
        occurrence.layer = "changed"


@pytest.mark.parametrize("path", ["parent-1", b"parent-1"])
def test_insertion_path_does_not_silently_split_text(source, path):
    with pytest.raises(TypeError, match="insertion_path"):
        replace(source, insertion_path=path)


@pytest.mark.parametrize("point", [(1, 2), (1, 2, float("nan")), (True, 2, 3),
                                    (1, float("inf"), 3), ("1", 2, 3)])
def test_invalid_coordinates_rejected(source, point):
    with pytest.raises(ValueError, match="coordinates"):
        replace(source, position=point)


@pytest.mark.parametrize("fingerprint", ["", "a" * 63, "z" * 64])
def test_invalid_revision_fingerprint_rejected(fingerprint):
    with pytest.raises(ValueError, match="sha256"):
        DrawingRevision("synthetic.dxf", fingerprint)


def test_complete_suggestion_is_not_confirmation(candidate):
    assert not candidate.details.missing_fields
    assert candidate.status is ReviewStatus.PENDING
    confirmed = candidate.confirm(reviewed_by="demo reviewer", quantity_evidence="Q1 in A")
    assert confirmed.status is ReviewStatus.CONFIRMED
    assert confirmed.candidate.source is candidate.source
    assert candidate.status is ReviewStatus.PENDING


@pytest.mark.parametrize("field", ["name", "product_code", "specification", "unit", "quantity"])
def test_missing_data_cannot_be_confirmed(candidate, field):
    details = replace(candidate.details, **{field: None if field == "quantity" else "  "})
    pending = candidate.revise(details)
    assert field in pending.details.missing_fields
    with pytest.raises(ValueError, match=field):
        pending.confirm(reviewed_by="demo reviewer", quantity_evidence="Q1 in A")


@pytest.mark.parametrize("quantity", [Decimal("0"), Decimal("-1"), Decimal("NaN"),
                                      Decimal("Infinity"), Decimal("-Infinity")])
def test_invalid_quantity_rejected(quantity):
    with pytest.raises(ValueError, match="quantity"):
        DeviceDetails(quantity=quantity)


@pytest.mark.parametrize("quantity", [1, 1.2, True, "1"])
def test_ambiguous_quantity_types_rejected(quantity):
    with pytest.raises(TypeError, match="Decimal"):
        DeviceDetails(quantity=quantity)


@pytest.mark.parametrize("reviewer,evidence", [("", "Q1"), ("reviewer", " ")])
def test_confirmation_requires_reviewer_and_quantity_evidence(candidate, reviewer, evidence):
    with pytest.raises(ValueError):
        candidate.confirm(reviewed_by=reviewer, quantity_evidence=evidence)


def test_comparison_cannot_be_confirmed_even_by_direct_construction(candidate):
    comparison = replace(candidate, source_role=SourceRole.COMPARISON)
    with pytest.raises(ValueError, match="Comparison"):
        ConfirmedDevice(comparison, "demo reviewer", "Same Q1 as primary")


def test_editing_approval_returns_pending_without_changing_original(candidate):
    confirmed = candidate.confirm(reviewed_by="demo reviewer", quantity_evidence="Q1 in A")
    changed = confirmed.revise(replace(candidate.details, quantity=Decimal("2")))
    assert changed.status is ReviewStatus.PENDING
    assert changed.details.quantity == Decimal("2")
    assert changed.source == confirmed.candidate.source
    assert confirmed.candidate.details.quantity == Decimal("1")
    with pytest.raises(FrozenInstanceError):
        confirmed.candidate.details.quantity = Decimal("2")


def test_exclusion_keeps_reason_and_source(candidate):
    excluded = candidate.exclude(reviewed_by="demo reviewer", reason="Duplicate depiction")
    assert excluded.status is ReviewStatus.EXCLUDED
    assert excluded.reason == "Duplicate depiction"
    assert excluded.candidate.source is candidate.source
    assert excluded.revise(candidate.details).status is ReviewStatus.PENDING
    with pytest.raises(ValueError, match="reason"):
        ExcludedDevice(candidate, "demo reviewer", " ")


def test_enum_fields_do_not_silently_accept_unparsed_strings(candidate, source):
    with pytest.raises(TypeError, match="source_role"):
        replace(candidate, source_role="primary")
    with pytest.raises(TypeError, match="entity_type"):
        replace(source, entity_type="INSERT")
