"""End-to-end matching from the synthetic drawing to the sample catalog."""

import json
from decimal import Decimal
from pathlib import Path

import pytest

from panelbom.core.candidate_extractor import extract_candidates
from panelbom.core.catalog_io import Catalog, load_catalog_from_csv
from panelbom.core.dxf_reader import read_dxf
from panelbom.core.matching import (
    MatchStatus,
    match_candidate,
    match_candidates,
)
from panelbom.core.models import (
    CadEntityType,
    DeviceCandidate,
    DeviceDetails,
    DrawingRevision,
    RawAttribute,
    ReviewStatus,
    SourceReference,
    SourceRole,
)
from panelbom.core.region_filter import PanelRegion, Rectangle, select_region

ROOT = Path(__file__).resolve().parents[2]
DXF_PATH = ROOT / "tests/fixtures/dxf/synthetic_panel_v1.dxf"
EXPECTED_PATH = ROOT / "tests/fixtures/expected/synthetic_panel_v1.json"
CATALOG_PATH = ROOT / "tests/fixtures/catalogs/sample_electrical_catalog.csv"


@pytest.fixture(scope="module")
def catalog() -> Catalog:
    return load_catalog_from_csv(CATALOG_PATH)


@pytest.fixture(scope="module")
def expected() -> dict:
    return json.loads(EXPECTED_PATH.read_text(encoding="utf-8"))


def region_for(imported, row: dict, panel_id: str) -> PanelRegion:
    return PanelRegion(
        row["id"],
        panel_id,
        imported.drawing,
        Rectangle(*row["bounds"]),
        SourceRole(row["role"]),
        (row["layer"],),
    )


def candidates_for_region(expected: dict, region_id: str):
    imported = read_dxf(DXF_PATH)
    row = next(item for item in expected["regions"] if item["id"] == region_id)
    selection = select_region(imported, region_for(imported, row, region_id))
    return extract_candidates(selection)


def tag_of(candidate: DeviceCandidate) -> str:
    attributes = {item.tag: item.text for item in candidate.source.attributes}
    return attributes["TAG"]


def make_cad_candidate(
    *,
    name: str,
    specification: str,
    tag: str,
    candidate_id: str,
    panel_id: str = "A",
) -> DeviceCandidate:
    source = SourceReference(
        drawing=DrawingRevision("synthetic_panel_v1.dxf", "b" * 64),
        handle="1A",
        entity_type=CadEntityType.INSERT,
        layer="DEMO_PRIMARY_A",
        position=(0.0, 0.0, 0.0),
        attributes=(
            RawAttribute("TAG", tag),
            RawAttribute("DEVICE", name),
            RawAttribute("RATING", specification),
            RawAttribute("UNIT", "cái"),
        ),
        block_name="DEMO_DEVICE",
    )
    details = DeviceDetails(
        name=name,
        product_code="",
        specification=specification,
        unit="cái",
        quantity=Decimal("1"),
    )
    return DeviceCandidate(
        candidate_id=candidate_id,
        panel_id=panel_id,
        source=source,
        source_role=SourceRole.PRIMARY,
        details=details,
    )


def test_region_a_candidates_match_expected_catalog_codes(catalog, expected):
    extraction = candidates_for_region(expected, "A")
    results = match_candidates(extraction.candidates, catalog)
    by_tag = {tag_of(candidate): result for candidate, result in zip(
        extraction.candidates, results
    )}

    assert [tag_of(candidate) for candidate in extraction.candidates] == [
        "Q0",
        "Q1",
        "Q2",
        "Q3",
        "B0",
    ]

    q0 = by_tag["Q0"]
    assert q0.status is MatchStatus.EXACT
    assert q0.best_match is not None
    assert q0.best_match.item.part_no == "ABN103c 100A"
    assert q0.best_match.score == 100.0
    assert "bí danh" in q0.best_match.reason

    for tag in ("Q1", "Q2"):
        result = by_tag[tag]
        assert result.status is MatchStatus.EXACT
        assert result.best_match is not None
        assert result.best_match.item.part_no == "MCB-1P-16A"
        assert result.best_match.score == 100.0

    q3 = by_tag["Q3"]
    assert q3.status in {MatchStatus.EXACT, MatchStatus.AMBIGUOUS}
    assert q3.best_match is not None
    assert q3.best_match.item.part_no == "MCB-1P-16A"
    assert q3.best_match.score >= 95.0

    b0 = by_tag["B0"]
    assert b0.status is MatchStatus.AMBIGUOUS
    assert len(b0.matches) >= 2
    assert {match.item.part_no for match in b0.matches[:2]} == {
        "ABN103c 100A",
        "ABS203c 150A",
    }
    assert b0.matches[0].score - b0.matches[1].score <= 10.0

    assert all(
        candidate.status is ReviewStatus.PENDING
        for candidate in extraction.candidates
    )
    assert all(result.query_text for result in results)


def test_comparison_candidate_matches_without_changing_source_role(catalog, expected):
    extraction = candidates_for_region(expected, "A_COMPARISON")
    assert len(extraction.candidates) == 1
    candidate = extraction.candidates[0]

    result = match_candidate(candidate, catalog)

    assert candidate.source_role is SourceRole.COMPARISON
    assert candidate.status is ReviewStatus.PENDING
    assert result.status is MatchStatus.EXACT
    assert result.best_match is not None
    assert result.best_match.item.part_no == "ABN103c 100A"


def test_cad_like_den_bao_and_cau_chi_candidates_match_catalog(catalog):
    # The synthetic drawing only contains MCCB/MCB inserts. These candidates
    # use the same immutable CAD evidence model for the other required devices.
    den_bao = make_cad_candidate(
        name="Đèn báo pha",
        specification="220V",
        tag="H1",
        candidate_id="A:H1",
    )
    cau_chi = make_cad_candidate(
        name="Cầu chì 10A",
        specification="",
        tag="F1",
        candidate_id="A:F1",
    )

    den_bao_result = match_candidate(den_bao, catalog)
    cau_chi_result = match_candidate(cau_chi, catalog)

    assert den_bao_result.status is MatchStatus.EXACT
    assert den_bao_result.best_match is not None
    assert den_bao_result.best_match.item.part_no == "ĐP-220V"

    assert cau_chi_result.status is MatchStatus.EXACT
    assert cau_chi_result.best_match is not None
    assert cau_chi_result.best_match.item.part_no == "CC-10A"
    assert cau_chi_result.best_match.score >= 95.0
    assert den_bao.status is ReviewStatus.PENDING
    assert cau_chi.status is ReviewStatus.PENDING


def test_unrelated_cad_candidate_returns_no_match(catalog):
    candidate = make_cad_candidate(
        name="Thiết bị không có trong danh mục",
        specification="999V",
        tag="X1",
        candidate_id="A:X1",
    )

    result = match_candidate(candidate, catalog)

    assert result.status is MatchStatus.NO_MATCH
    assert result.best_match is None
    assert result.matches == ()
    assert candidate.status is ReviewStatus.PENDING
