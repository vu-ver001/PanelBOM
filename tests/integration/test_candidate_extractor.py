"""Compare extraction through the production reader and region filter to the oracle."""

import json
from collections import Counter
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from panelbom.core.candidate_extractor import extract_candidates
from panelbom.core.dxf_reader import read_dxf
from panelbom.core.models import CadEntityType, DeviceDetails, ReviewStatus, SourceRole
from panelbom.core.read_support import ImportBlockedError, ReadIssue
from panelbom.core.region_filter import PanelRegion, Rectangle, select_region

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests/fixtures/dxf/synthetic_panel_v1.dxf"
EXPECTED = ROOT / "tests/fixtures/expected/synthetic_panel_v1.json"


def load_expected():
    return json.loads(EXPECTED.read_text(encoding="utf-8"))


def region_for(imported, row, panel_id, *, restrict_layer=True):
    return PanelRegion(
        row["id"],
        panel_id,
        imported.drawing,
        Rectangle(*row["bounds"]),
        SourceRole(row["role"]),
        (row["layer"],) if restrict_layer else None,
    )


def tag_of(candidate):
    attributes = {item.tag: item.text for item in candidate.source.attributes}
    return attributes["TAG"]


def candidates_by_tag(result):
    return {tag_of(candidate): candidate for candidate in result.candidates}


def test_region_a_matches_manual_review_scenario():
    expected = load_expected()
    imported = read_dxf(FIXTURE)
    row = next(item for item in expected["regions"] if item["id"] == "A")
    selection = select_region(imported, region_for(imported, row, "A"))
    result = extract_candidates(selection)

    assert [tag_of(candidate) for candidate in result.candidates] == row["expected_tags"]
    assert row["expected_tags"] == ["Q0", "Q1", "Q2", "Q3", "B0"]
    assert result.ignored_sources == ()
    assert all(candidate.panel_id == "A" for candidate in result.candidates)
    assert all(
        candidate.source_role is SourceRole.PRIMARY for candidate in result.candidates
    )
    assert all(candidate.status is ReviewStatus.PENDING for candidate in result.candidates)
    assert len({candidate.candidate_id for candidate in result.candidates}) == 5

    by_tag = candidates_by_tag(result)
    assert by_tag["Q0"].details == DeviceDetails(
        "MCCB", "DEMO-MCCB-100", "3P 100A", "cái", Decimal("1")
    )
    assert by_tag["Q1"].details == DeviceDetails(
        "MCB", "DEMO-MCB-16", "1P 16A", "cái", Decimal("1")
    )
    assert by_tag["Q2"].details == by_tag["Q1"].details
    assert by_tag["B0"].details == DeviceDetails(
        "MCCB", "DEMO-MCCB-50", "3P 50A", "cái", Decimal("1")
    )
    assert by_tag["Q3"].details == DeviceDetails(
        "MCB", "", "", "cái", Decimal("1")
    )

    review = expected["manual_review_scenario"]
    assert review["region_id"] == row["id"]
    assert set(review["confirmed_tags"]).isdisjoint(review["pending_tags"])
    assert set(review["confirmed_tags"]) | set(review["pending_tags"]) == set(by_tag)
    assert review["pending_tags"] == ["Q3"]
    assert review["pending_reason"].startswith("Q3 has no RATING or CODE")
    assert by_tag["Q3"].details.missing_fields == ("product_code", "specification")
    with pytest.raises(ValueError, match="product_code"):
        by_tag["Q3"].confirm(reviewed_by="reviewer", quantity_evidence="Q3 in A")
    assert review["final_export_allowed"] is False


def test_region_a_text_notes_are_ignored_when_layer_is_not_restricted():
    expected = load_expected()
    imported = read_dxf(FIXTURE)
    row = next(item for item in expected["regions"] if item["id"] == "A")
    selection = select_region(
        imported, region_for(imported, row, "A", restrict_layer=False)
    )
    assert len(selection.sources) == 8
    result = extract_candidates(selection)

    assert [tag_of(candidate) for candidate in result.candidates] == row["expected_tags"]
    assert Counter(
        ignored.source.entity_type for ignored in result.ignored_sources
    ) == Counter({CadEntityType.TEXT: 2, CadEntityType.MTEXT: 1})
    ignored_text = {ignored.source.raw_text for ignored in result.ignored_sources}
    assert {"TỦ MẪU A - MCCB MCB công tơ", "kWh", expected["raw_mtext"]} <= ignored_text


def test_region_b_and_comparison_keep_their_identity_and_role():
    expected = load_expected()
    imported = read_dxf(FIXTURE)
    rows = {item["id"]: item for item in expected["regions"]}

    b_result = extract_candidates(
        select_region(imported, region_for(imported, rows["B"], "B"))
    )
    assert [tag_of(candidate) for candidate in b_result.candidates] == ["Q1"]
    b_candidate = b_result.candidates[0]
    assert b_candidate.panel_id == "B"
    assert b_candidate.source_role is SourceRole.PRIMARY
    assert b_candidate.details == DeviceDetails(
        "MCB", "DEMO-MCB-20", "2P 20A", "cái", Decimal("1")
    )

    comparison_result = extract_candidates(
        select_region(imported, region_for(imported, rows["A_COMPARISON"], "A"))
    )
    assert [tag_of(candidate) for candidate in comparison_result.candidates] == ["Q0"]
    comparison = comparison_result.candidates[0]
    assert comparison.panel_id == "A"
    assert comparison.source_role is SourceRole.COMPARISON
    assert comparison.details == DeviceDetails(
        "MCCB", "DEMO-MCCB-100", "3P 100A", "cái", Decimal("1")
    )
    with pytest.raises(ValueError, match="Comparison"):
        comparison.confirm(reviewed_by="reviewer", quantity_evidence="Comparison Q0")


def test_every_known_insert_becomes_a_candidate_but_no_text_does():
    expected = load_expected()
    imported = read_dxf(FIXTURE)
    whole_drawing = PanelRegion(
        "all", "ALL", imported.drawing, Rectangle(-10, 0, 300, 180), SourceRole.PRIMARY
    )
    result = extract_candidates(select_region(imported, whole_drawing))

    assert len(result.candidates) == expected["modelspace_counts"]["INSERT"] == 8
    assert all(
        candidate.source.entity_type is CadEntityType.INSERT
        for candidate in result.candidates
    )
    assert Counter(tag_of(candidate) for candidate in result.candidates) == Counter(
        {"Q0": 2, "Q1": 2, "Q2": 1, "Q3": 1, "B0": 1, "OUT": 1}
    )
    assert Counter(
        ignored.source.entity_type for ignored in result.ignored_sources
    ) == Counter({CadEntityType.TEXT: 4, CadEntityType.MTEXT: 1})
    ignored_text = {ignored.source.raw_text for ignored in result.ignored_sources}
    assert set(expected["texts"]) <= ignored_text
    assert expected["raw_mtext"] in ignored_text
    assert all(ignored.reason for ignored in result.ignored_sources)
    assert all(
        "INSERT" in ignored.reason for ignored in result.ignored_sources
        if ignored.source.entity_type is not CadEntityType.INSERT
    )


def test_import_blocker_stops_extraction_after_region_selection():
    expected = load_expected()
    imported = read_dxf(FIXTURE)
    blocked = replace(
        imported,
        issues=(ReadIssue("unsupported_entity", "Unknown Modelspace entity"),),
    )
    row = next(item for item in expected["regions"] if item["id"] == "A")
    selection = select_region(blocked, region_for(blocked, row, "A"))

    assert len(selection.sources) == 5
    with pytest.raises(ImportBlockedError, match="unsupported_entity"):
        extract_candidates(selection)
