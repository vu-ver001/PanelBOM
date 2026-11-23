"""Unit tests for rule-based and fuzzy catalog matching."""

from dataclasses import FrozenInstanceError
from decimal import Decimal
from pathlib import Path

import pytest

import panelbom.core as core
from panelbom.core.catalog_io import Catalog, CatalogItem, load_catalog_from_csv
from panelbom.core.matching import (
    CatalogMatch,
    MatchConfidence,
    MatchResult,
    MatchStatus,
    match_candidate,
    match_candidates,
    match_query,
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

ROOT = Path(__file__).resolve().parents[2]
CATALOG_PATH = ROOT / "tests/fixtures/catalogs/sample_electrical_catalog.csv"
EMPTY_SHA256 = "0" * 64


@pytest.fixture(scope="module")
def catalog() -> Catalog:
    return load_catalog_from_csv(CATALOG_PATH)


def make_catalog(*items: CatalogItem) -> Catalog:
    return Catalog(tuple(items), Path("memory-catalog.csv"), EMPTY_SHA256)


def make_candidate(
    *,
    name: str = "",
    product_code: str = "",
    specification: str = "",
    block_name: str = "BLOCK",
    raw_text: str = "",
    attributes: tuple[tuple[str, str], ...] = (),
    candidate_id: str = "C1",
    panel_id: str = "P1",
) -> DeviceCandidate:
    source = SourceReference(
        drawing=DrawingRevision("unit-test.dxf", "a" * 64),
        handle="1A",
        entity_type=CadEntityType.INSERT,
        layer="TEST",
        position=(0.0, 0.0, 0.0),
        raw_text=raw_text,
        attributes=tuple(RawAttribute(tag, text) for tag, text in attributes),
        block_name=block_name,
    )
    details = DeviceDetails(
        name=name,
        product_code=product_code,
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


def test_exact_part_no_is_case_and_whitespace_insensitive(catalog):
    result = match_query("  abn103c 100a  ", catalog)

    assert result.status is MatchStatus.EXACT
    assert result.query_text == "abn103c 100a"
    assert result.best_match is not None
    assert result.best_match.item.part_no == "ABN103c 100A"
    assert result.best_match.score == 100.0
    assert result.best_match.confidence is MatchConfidence.EXACT
    assert result.best_match.reason == "Khớp chính xác mã hàng catalog"
    assert result.best_match == result.matches[0]


def test_partial_part_no_is_not_an_exact_match(catalog):
    result = match_query("ABN103c 100", catalog)

    assert result.status is MatchStatus.AMBIGUOUS
    assert result.best_match is not None
    assert result.best_match.item.part_no == "ABN103c 100A"
    assert result.best_match.score < 100.0


def test_exact_alias_returns_exact_match(catalog):
    result = match_query("mccb 3p 100a", catalog)

    assert result.status is MatchStatus.EXACT
    assert result.best_match is not None
    assert result.best_match.item.part_no == "ABN103c 100A"
    assert result.best_match.score == 100.0
    assert "bí danh" in result.best_match.reason


def test_shared_alias_is_ambiguous_with_all_candidates_at_100():
    shared = make_catalog(
        CatalogItem("A1", "Aptomat A", aliases=("MCCB 3P",)),
        CatalogItem("A2", "Aptomat B", aliases=("MCCB 3P",)),
    )

    result = match_query("MCCB 3P", shared)

    assert result.status is MatchStatus.AMBIGUOUS
    assert len(result.matches) == 2
    assert {match.item.part_no for match in result.matches} == {"A1", "A2"}
    assert all(match.score == 100.0 for match in result.matches)
    assert all(match.confidence is MatchConfidence.EXACT for match in result.matches)
    assert result.best_match == result.matches[0]


def test_shared_part_no_prefix_falls_back_to_ambiguous_fuzzy(catalog):
    shared = make_catalog(
        CatalogItem("ABN103c 100A", "Aptomat MCCB 3P 100A", specification="3P, 100A"),
        CatalogItem("ABN103c 125A", "Aptomat MCCB 3P 125A", specification="3P, 125A"),
    )

    result = match_query("ABN103c", shared)

    assert result.status is MatchStatus.AMBIGUOUS
    assert [match.score for match in result.matches] == [95.0, 95.0]


def test_fuzzy_typo_returns_best_match_with_reason(catalog):
    result = match_query("Aptomat MCCB 3P 100A Hyunday", catalog)

    assert result.best_match is not None
    assert result.best_match.item.part_no == "ABN103c 100A"
    assert result.best_match.score >= 50.0
    assert result.best_match.reason.startswith("So khớp tương đồng chuỗi (")
    assert result.best_match.reason.endswith("%)")
    assert result.matches


def test_fuzzy_vietnamese_accent_insensitive(catalog):
    result = match_query("Cau chi 10A", catalog)

    assert result.status is MatchStatus.EXACT
    assert result.best_match is not None
    assert result.best_match.item.part_no == "CC-10A"
    assert result.best_match.score >= 95.0


def test_close_scores_are_ambiguous(catalog):
    result = match_query("MCCB 3P 50A", catalog)

    assert result.status is MatchStatus.AMBIGUOUS
    assert len(result.matches) >= 2
    assert result.matches[0].score - result.matches[1].score <= 10.0
    assert {match.item.part_no for match in result.matches[:2]} == {
        "ABN103c 100A",
        "ABS203c 150A",
    }


def test_ambiguous_threshold_controls_close_scores():
    close = make_catalog(
        CatalogItem("A1", "Aptomat MCCB 3P 100A"),
        CatalogItem("A2", "Aptomat MCCB 3P 100A Hyundai"),
    )

    ambiguous = match_query(
        "Aptomat MCCB 3P 100A", close, ambiguous_threshold=10.0
    )
    exact = match_query("Aptomat MCCB 3P 100A", close, ambiguous_threshold=4.0)

    assert ambiguous.status is MatchStatus.AMBIGUOUS
    assert exact.status is MatchStatus.EXACT
    assert exact.best_match is not None
    assert exact.best_match.item.part_no == "A1"


@pytest.mark.parametrize("query", ["xyz", "", "   ", "INSERT", "cái"])
def test_no_match_for_unrelated_or_empty_queries(catalog, query):
    result = match_query(query, catalog)

    assert result.status is MatchStatus.NO_MATCH
    assert result.best_match is None
    assert result.matches == ()


def test_no_match_for_empty_catalog():
    result = match_query("ABN103c", make_catalog())

    assert result.status is MatchStatus.NO_MATCH
    assert result.best_match is None
    assert result.matches == ()


def test_min_score_filters_out_weak_candidates(catalog):
    filtered = match_query("MCCB 3P 50A", catalog, min_score=90.0)
    boundary = match_query("Cầu chì 10A", catalog, min_score=95.0)

    assert filtered.status is MatchStatus.NO_MATCH
    assert boundary.status is MatchStatus.EXACT
    assert boundary.best_match is not None
    assert boundary.best_match.score == 95.0


def test_top_k_limits_matches_but_keeps_ambiguity_detection(catalog):
    result = match_query("MCCB", catalog, top_k=1)

    assert result.status is MatchStatus.AMBIGUOUS
    assert len(result.matches) == 1
    assert result.best_match == result.matches[0]


def test_matches_are_sorted_by_descending_score(catalog):
    result = match_query("MCCB", catalog, top_k=5)

    scores = [match.score for match in result.matches]
    assert scores == sorted(scores, reverse=True)
    assert all(0.0 <= score <= 100.0 for score in scores)


def test_query_text_is_normalized_to_lowercase(catalog):
    result = match_query("  Aptomat   MCCB  ", catalog)

    assert result.query_text == "aptomat mccb"


@pytest.mark.parametrize(
    ("score", "expected"),
    [
        (100.0, MatchConfidence.EXACT),
        (99.99, MatchConfidence.HIGH),
        (85.0, MatchConfidence.HIGH),
        (84.99, MatchConfidence.MEDIUM),
        (65.0, MatchConfidence.MEDIUM),
        (64.99, MatchConfidence.LOW),
        (0.0, MatchConfidence.LOW),
    ],
)
def test_confidence_from_score_boundaries(score, expected):
    assert MatchConfidence.from_score(score) is expected


@pytest.mark.parametrize("score", [-0.1, 100.1, float("nan"), float("inf")])
def test_confidence_from_score_rejects_out_of_range(score):
    with pytest.raises(ValueError):
        MatchConfidence.from_score(score)


@pytest.mark.parametrize("score", [True, "90", None])
def test_confidence_from_score_rejects_wrong_type(score):
    with pytest.raises(TypeError):
        MatchConfidence.from_score(score)


def test_catalog_match_and_result_are_frozen(catalog):
    result = match_query("ABN103c 100A", catalog)
    match = result.best_match
    assert match is not None

    with pytest.raises(FrozenInstanceError):
        match.score = 50.0
    with pytest.raises(FrozenInstanceError):
        result.status = MatchStatus.NO_MATCH


def test_catalog_match_validates_its_fields(catalog):
    item = catalog.get("ABN103c 100A")
    assert item is not None

    with pytest.raises(TypeError):
        CatalogMatch("not-an-item", 100.0, MatchConfidence.EXACT, "reason")
    with pytest.raises(ValueError):
        CatalogMatch(item, -1.0, MatchConfidence.LOW, "reason")
    with pytest.raises(ValueError):
        CatalogMatch(item, 101.0, MatchConfidence.EXACT, "reason")
    with pytest.raises(TypeError):
        CatalogMatch(item, 100.0, "exact", "reason")
    with pytest.raises(ValueError):
        CatalogMatch(item, 100.0, MatchConfidence.EXACT, "   ")


def test_match_result_validates_its_fields(catalog):
    item = catalog.get("ABN103c 100A")
    assert item is not None
    match = CatalogMatch(item, 100.0, MatchConfidence.EXACT, "reason")

    with pytest.raises(TypeError):
        MatchResult("exact", "query", match, (match,))
    with pytest.raises(TypeError):
        MatchResult(MatchStatus.EXACT, 1, match, (match,))
    with pytest.raises(ValueError):
        MatchResult(MatchStatus.NO_MATCH, "query", None, (match,))
    with pytest.raises(ValueError):
        MatchResult(MatchStatus.EXACT, "query", None, ())
    with pytest.raises(ValueError):
        MatchResult(MatchStatus.EXACT, "query", match, ())

    converted = MatchResult(MatchStatus.EXACT, "query", match, [match])
    assert converted.matches == (match,)
    assert isinstance(converted.matches, tuple)


def test_public_api_exports_matching_contract():
    for name in (
        "CatalogMatch",
        "MatchConfidence",
        "MatchResult",
        "MatchStatus",
        "match_candidate",
        "match_candidates",
        "match_query",
    ):
        assert hasattr(core, name)
        assert name in core.__all__


def test_matching_module_has_no_qt_dependency():
    source = (ROOT / "src/panelbom/core/matching.py").read_text(encoding="utf-8")

    assert "PySide6" not in source
    assert "PyQt" not in source
    assert "from panelbom.ui" not in source


def test_match_candidate_uses_product_code(catalog):
    candidate = make_candidate(product_code="  abn103c 100a  ")

    result = match_candidate(candidate, catalog)

    assert result.status is MatchStatus.EXACT
    assert result.best_match is not None
    assert result.best_match.item.part_no == "ABN103c 100A"
    assert result.best_match.reason == "Khớp chính xác mã hàng catalog"
    assert "abn103c 100a" in result.query_text


def test_match_candidate_uses_name_and_specification(catalog):
    candidate = make_candidate(name="Aptomat MCCB", specification="3P 100A")

    result = match_candidate(candidate, catalog)

    assert result.status is MatchStatus.EXACT
    assert result.best_match is not None
    assert result.best_match.item.part_no == "ABN103c 100A"
    assert "aptomat mccb" in result.query_text
    assert "3p 100a" in result.query_text


def test_match_candidate_uses_cad_attributes_for_alias(catalog):
    candidate = make_candidate(
        attributes=(
            ("TAG", "X1"),
            ("DEVICE", "MCCB"),
            ("POLES", "3P"),
            ("RATING", "100A"),
            ("CODE", ""),
            ("UNIT", "cái"),
        )
    )

    result = match_candidate(candidate, catalog)

    assert result.status is MatchStatus.EXACT
    assert result.best_match is not None
    assert result.best_match.item.part_no == "ABN103c 100A"
    assert "bí danh" in result.best_match.reason
    assert result.query_text == "mccb 3p 100a"


def test_match_candidate_uses_block_name_for_alias(catalog):
    candidate = make_candidate(block_name="MCCB 3P 100A")

    result = match_candidate(candidate, catalog)

    assert result.status is MatchStatus.EXACT
    assert result.best_match is not None
    assert result.best_match.item.part_no == "ABN103c 100A"
    assert "bí danh" in result.best_match.reason


def test_match_candidate_uses_raw_text_for_part_no(catalog):
    candidate = make_candidate(raw_text="ABN103c 100A")

    result = match_candidate(candidate, catalog)

    assert result.status is MatchStatus.EXACT
    assert result.best_match is not None
    assert result.best_match.item.part_no == "ABN103c 100A"
    assert result.best_match.reason == "Khớp chính xác mã hàng catalog"


def test_match_candidate_ignores_junk_words(catalog):
    candidate = make_candidate(
        name="INSERT",
        attributes=(("TAG", "DEFAULT"), ("DEVICE", "BLOCK"), ("UNIT", "cái")),
        block_name="BLOCK",
    )

    result = match_candidate(candidate, catalog)

    assert result.status is MatchStatus.NO_MATCH
    assert result.query_text == ""
    assert result.best_match is None


def test_match_candidate_query_text_excludes_generic_block_name(catalog):
    candidate = make_candidate(
        name="MCCB",
        product_code="DEMO-MCCB-100",
        specification="3P 100A",
        block_name="DEMO_DEVICE",
    )

    result = match_candidate(candidate, catalog)

    assert "mccb" in result.query_text
    assert "3p 100a" in result.query_text
    assert "demo-mccb-100" in result.query_text
    assert "demo_device" not in result.query_text


def test_match_candidate_can_be_ambiguous(catalog):
    candidate = make_candidate(name="MCCB", specification="3P 50A")

    result = match_candidate(candidate, catalog)

    assert result.status is MatchStatus.AMBIGUOUS
    assert result.best_match is not None
    assert result.best_match.item.part_no in {"ABN103c 100A", "ABS203c 150A"}
    assert len(result.matches) >= 2
    assert result.matches[0].score - result.matches[1].score <= 10.0


def test_match_candidate_can_return_no_match(catalog):
    candidate = make_candidate(name="Thiết bị không tồn tại", specification="999V")

    result = match_candidate(candidate, catalog)

    assert result.status is MatchStatus.NO_MATCH
    assert result.best_match is None
    assert result.matches == ()


def test_exact_part_no_beats_name_and_specification(catalog):
    candidate = make_candidate(
        name="Cầu chì",
        product_code="ABN103c 100A",
        specification="10A",
    )

    result = match_candidate(candidate, catalog)

    assert result.status is MatchStatus.EXACT
    assert result.best_match is not None
    assert result.best_match.item.part_no == "ABN103c 100A"
    assert result.best_match.reason == "Khớp chính xác mã hàng catalog"


def test_match_candidates_preserves_order_and_pending_status(catalog):
    candidates = (
        make_candidate(name="MCCB", specification="3P 100A", candidate_id="C1"),
        make_candidate(name="MCB", specification="1P 16A", candidate_id="C2"),
        make_candidate(name="MCCB", specification="3P 50A", candidate_id="C3"),
    )

    results = match_candidates(candidates, catalog)

    assert isinstance(results, tuple)
    assert len(results) == 3
    assert results[0].best_match is not None
    assert results[0].best_match.item.part_no == "ABN103c 100A"
    assert results[1].best_match is not None
    assert results[1].best_match.item.part_no == "MCB-1P-16A"
    assert results[2].status is MatchStatus.AMBIGUOUS
    assert all(candidate.status is ReviewStatus.PENDING for candidate in candidates)


def test_match_candidates_accepts_generator(catalog):
    candidates = (
        make_candidate(name=name, candidate_id=f"C{index}")
        for index, name in enumerate(("MCCB", "MCB"), start=1)
    )

    results = match_candidates(candidates, catalog)

    assert len(results) == 2


def test_match_candidates_handles_empty_iterable(catalog):
    assert match_candidates((), catalog) == ()


def test_match_candidates_rejects_text(catalog):
    with pytest.raises(TypeError):
        match_candidates("not-a-list", catalog)


def test_match_candidate_rejects_non_candidate(catalog):
    with pytest.raises(TypeError):
        match_candidate("not-a-candidate", catalog)


def test_match_query_rejects_wrong_types(catalog):
    with pytest.raises(TypeError):
        match_query(123, catalog)
    with pytest.raises(TypeError):
        match_query("ABN103c", object())


@pytest.mark.parametrize("top_k", [0, -1, True, 1.5])
def test_match_query_rejects_invalid_top_k(catalog, top_k):
    with pytest.raises(ValueError):
        match_query("ABN103c", catalog, top_k=top_k)


@pytest.mark.parametrize(
    ("min_score", "ambiguous_threshold"),
    [
        (-1.0, 10.0),
        (101.0, 10.0),
        (float("nan"), 10.0),
        (50.0, -1.0),
        (50.0, 101.0),
        (50.0, float("inf")),
    ],
)
def test_match_query_rejects_invalid_score_options(
    catalog, min_score, ambiguous_threshold
):
    with pytest.raises(ValueError):
        match_query(
            "ABN103c",
            catalog,
            min_score=min_score,
            ambiguous_threshold=ambiguous_threshold,
        )


def test_match_query_rejects_bool_score_option(catalog):
    with pytest.raises(TypeError):
        match_query("ABN103c", catalog, min_score=True)
