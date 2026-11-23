"""Rule-based and fuzzy matching of CAD candidates against the master catalog."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from difflib import SequenceMatcher
from enum import StrEnum
from functools import lru_cache
from math import isfinite

from panelbom.core.catalog_io import Catalog, CatalogItem
from panelbom.core.models import DeviceCandidate

_MIN_EXACT_FUZZY_SCORE = 95.0
_MAX_SCORE = 100.0

# Generic CAD vocabulary and unit words do not identify a product.
_STOPWORDS = frozenset(
    {
        "block",
        "bo",
        "cad",
        "cai",
        "chiec",
        "default",
        "demo",
        "device",
        "ea",
        "each",
        "insert",
        "met",
        "meter",
        "metre",
        "na",
        "none",
        "null",
        "pc",
        "pcs",
        "set",
        "unknown",
    }
)
_IGNORED_TAGS = frozenset({"TAG", "UNIT"})
_NAME_TAGS = frozenset(
    {"CATEGORY", "DESCRIPTION", "DEVICE", "DEVICE_NAME", "NAME", "TYPE"}
)
_SPEC_TAGS = frozenset(
    {
        "CAPACITY",
        "CURRENT",
        "POLES",
        "RATING",
        "SIZE",
        "SPEC",
        "SPECIFICATION",
        "VOLTAGE",
    }
)
_CODE_TAGS = frozenset(
    {
        "CODE",
        "ITEM_CODE",
        "MODEL",
        "PARTNUMBER",
        "PART_NO",
        "PART_NUMBER",
        "PRODUCT_CODE",
        "SKU",
    }
)
_TRANSLATION = str.maketrans({"¹": "1", "²": "2", "³": "3", "×": "x"})


class MatchStatus(StrEnum):
    """The three review-safe outcomes of a catalog lookup."""

    EXACT = "exact"
    AMBIGUOUS = "ambiguous"
    NO_MATCH = "no_match"


class MatchConfidence(StrEnum):
    """A score band shown to the reviewer."""

    EXACT = "exact"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"

    @classmethod
    def from_score(cls, score: float) -> "MatchConfidence":
        """Return the confidence band for a score in the inclusive 0-100 range."""
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            raise TypeError("score must be a real number")
        value = float(score)
        if not isfinite(value) or not 0.0 <= value <= _MAX_SCORE:
            raise ValueError("score must be finite and between 0 and 100")
        if value >= _MAX_SCORE:
            return cls.EXACT
        if value >= 85.0:
            return cls.HIGH
        if value >= 65.0:
            return cls.MEDIUM
        return cls.LOW


@dataclass(frozen=True)
class CatalogMatch:
    """One ranked catalog suggestion with its evidence score."""

    item: CatalogItem
    score: float
    confidence: MatchConfidence
    reason: str

    def __post_init__(self) -> None:
        if not isinstance(self.item, CatalogItem):
            raise TypeError("item must be a CatalogItem")
        if isinstance(self.score, bool) or not isinstance(self.score, (int, float)):
            raise TypeError("score must be a real number")
        score = float(self.score)
        if not isfinite(score) or not 0.0 <= score <= _MAX_SCORE:
            raise ValueError("score must be finite and between 0 and 100")
        object.__setattr__(self, "score", score)
        if not isinstance(self.confidence, MatchConfidence):
            raise TypeError("confidence must be a MatchConfidence")
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("reason must be nonblank text")
        object.__setattr__(self, "reason", self.reason.strip())


@dataclass(frozen=True)
class MatchResult:
    """A review-safe match outcome; best_match is always the first suggestion."""

    status: MatchStatus
    query_text: str
    best_match: CatalogMatch | None
    matches: tuple[CatalogMatch, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.status, MatchStatus):
            raise TypeError("status must be a MatchStatus")
        if not isinstance(self.query_text, str):
            raise TypeError("query_text must be text")
        if self.best_match is not None and not isinstance(self.best_match, CatalogMatch):
            raise TypeError("best_match must be a CatalogMatch or None")
        if isinstance(self.matches, (str, bytes)):
            raise TypeError("matches must be a collection of CatalogMatch objects")
        matches = tuple(self.matches)
        if any(not isinstance(match, CatalogMatch) for match in matches):
            raise TypeError("matches must contain CatalogMatch objects")
        object.__setattr__(self, "matches", matches)
        if self.best_match is not None and self.best_match not in matches:
            raise ValueError("best_match must be one of matches")
        if self.status is MatchStatus.NO_MATCH and matches:
            raise ValueError("NO_MATCH results cannot contain matches")
        if self.status is not MatchStatus.NO_MATCH and not matches:
            raise ValueError("matched results must contain at least one match")


@dataclass(frozen=True)
class _FieldProfile:
    tokens: tuple[str, ...]
    token_set: frozenset[str]


@dataclass(frozen=True)
class _ItemProfile:
    fields: tuple[_FieldProfile, ...]
    tokens: tuple[str, ...]
    token_set: frozenset[str]


@dataclass(frozen=True)
class _CandidateQuery:
    text: str
    exact_values: tuple[str, ...]
    alias_values: tuple[str, ...]
    name_values: tuple[str, ...]
    spec_values: tuple[str, ...]
    code_values: tuple[str, ...]
    other_values: tuple[str, ...]


def _display_text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).split())


def _normalized_text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


def _fold(value: str) -> str:
    text = unicodedata.normalize("NFC", value).casefold().replace("đ", "d")
    text = unicodedata.normalize("NFD", text)
    text = "".join(character for character in text if unicodedata.category(character) != "Mn")
    return text.translate(_TRANSLATION)


def _tokens(value: str) -> tuple[str, ...]:
    normalized = re.sub(r"[^a-z0-9]+", " ", _fold(value))
    return tuple(
        token
        for token in normalized.split()
        if len(token) > 1 and token not in _STOPWORDS
    )


def _nonblank_unique(values: Iterable[str]) -> tuple[str, ...]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if not isinstance(value, str):
            continue
        display = _display_text(value)
        if not display:
            continue
        key = _fold(display)
        if key in seen:
            continue
        seen.add(key)
        result.append(display)
    return tuple(result)


def _meaningful_unique(values: Iterable[str]) -> tuple[str, ...]:
    result: list[str] = []
    seen: set[tuple[str, ...]] = set()
    for value in values:
        if not isinstance(value, str):
            continue
        display = _display_text(value)
        tokens = _tokens(display)
        if not tokens or tokens in seen:
            continue
        seen.add(tokens)
        result.append(display)
    return tuple(result)


def _is_generic_value(value: str) -> bool:
    raw_tokens = re.findall(r"[a-z0-9]+", _fold(value))
    return bool(raw_tokens) and all(token in _STOPWORDS for token in raw_tokens)


def _compact_values(values: Iterable[str]) -> tuple[str, ...]:
    result: list[str] = []
    seen_tokens: set[str] = set()
    for value in values:
        display = _display_text(value)
        tokens = set(_tokens(display))
        if not tokens or tokens <= seen_tokens:
            continue
        seen_tokens.update(tokens)
        result.append(display)
    return tuple(result)


@lru_cache(maxsize=4096)
def _item_profile(item: CatalogItem) -> _ItemProfile:
    texts = (
        item.part_no,
        item.name,
        item.manufacturer,
        item.specification,
        item.category,
        *item.aliases,
    )
    fields: list[_FieldProfile] = []
    all_tokens: list[str] = []
    for text in texts:
        tokens = _tokens(text)
        if not tokens:
            continue
        fields.append(_FieldProfile(tokens, frozenset(tokens)))
        all_tokens.extend(tokens)
    return _ItemProfile(tuple(fields), tuple(all_tokens), frozenset(all_tokens))


def _similarity(
    query_tokens: tuple[str, ...],
    query_set: frozenset[str],
    target_tokens: tuple[str, ...],
    target_set: frozenset[str],
) -> float:
    if not target_tokens:
        return 0.0
    intersection = len(query_set & target_set)
    coverage = intersection / len(query_set)
    union = query_set | target_set
    jaccard = intersection / len(union) if union else 0.0
    sequence = SequenceMatcher(
        None,
        " ".join(query_tokens),
        " ".join(target_tokens),
        autojunk=False,
    ).ratio()
    token_sort = SequenceMatcher(
        None,
        " ".join(sorted(query_set)),
        " ".join(sorted(target_set)),
        autojunk=False,
    ).ratio()
    return _MAX_SCORE * (
        0.60 * coverage
        + 0.15 * jaccard
        + 0.15 * sequence
        + 0.10 * token_sort
    )


def _text_score(query: str, item: CatalogItem) -> float:
    """Score a free-text query against one catalog item's searchable fields."""
    query_tokens = _tokens(query)
    if not query_tokens:
        return 0.0
    query_set = frozenset(query_tokens)
    profile = _item_profile(item)
    if not profile.token_set:
        return 0.0

    # Exact field equality is stronger than a token subset spread across fields.
    for field in profile.fields:
        if query_set == field.token_set:
            return _MAX_SCORE
    if query_set == profile.token_set:
        return _MAX_SCORE
    if query_set <= profile.token_set:
        return _MIN_EXACT_FUZZY_SCORE

    best = 0.0
    for field in profile.fields:
        best = max(best, _similarity(query_tokens, query_set, field.tokens, field.token_set))
    best = max(best, _similarity(query_tokens, query_set, profile.tokens, profile.token_set))
    return min(_MAX_SCORE, best)


def _average_text_score(values: tuple[str, ...], item: CatalogItem) -> float:
    if not values:
        return 0.0
    return sum(_text_score(value, item) for value in values) / len(values)


def _candidate_item_score(query: _CandidateQuery, item: CatalogItem) -> float:
    groups: list[tuple[float, float]] = []
    if query.name_values:
        groups.append((0.45, _average_text_score(query.name_values, item)))
    if query.spec_values:
        groups.append((0.45, _average_text_score(query.spec_values, item)))
    if query.other_values:
        groups.append((0.10, _average_text_score(query.other_values, item)))

    if groups:
        total_weight = sum(weight for weight, _ in groups)
        score = sum(weight * value for weight, value in groups) / total_weight
    else:
        score = 0.0

    if query.code_values:
        code_score = _average_text_score(query.code_values, item)
        if not groups:
            score = code_score
        elif code_score >= _MIN_EXACT_FUZZY_SCORE:
            score = min(_MAX_SCORE, score + 5.0)
    return score


def _build_candidate_query(candidate: DeviceCandidate) -> _CandidateQuery:
    details = candidate.details
    source = candidate.source
    name_values: list[str] = [details.name]
    spec_values: list[str] = [details.specification]
    code_values: list[str] = [details.product_code]
    other_values: list[str] = [source.raw_text]
    if source.block_name:
        other_values.append(source.block_name)

    exact_values: list[str] = [
        details.product_code,
        details.name,
        details.specification,
        source.raw_text,
    ]
    if source.block_name:
        exact_values.append(source.block_name)

    attribute_values: list[str] = []
    for attribute in source.attributes:
        tag = _display_text(attribute.tag).upper()
        text = _display_text(attribute.text)
        if not text or tag in _IGNORED_TAGS:
            continue
        exact_values.append(text)
        attribute_values.append(text)
        if tag in _NAME_TAGS:
            name_values.append(text)
        elif tag in _SPEC_TAGS:
            spec_values.append(text)
        elif tag in _CODE_TAGS:
            code_values.append(text)
        else:
            other_values.append(text)

    meaningful_name = _meaningful_unique(name_values)
    meaningful_spec = _meaningful_unique(spec_values)
    meaningful_code = _meaningful_unique(code_values)
    meaningful_other = _meaningful_unique(other_values)
    meaningful_exact = tuple(
        value for value in _nonblank_unique(exact_values)
        if not _is_generic_value(value)
    )

    alias_values: list[str] = list(meaningful_exact)
    alias_values.extend(
        (
            " ".join((details.name, details.specification)),
            " ".join((details.product_code, details.name, details.specification)),
            " ".join(meaningful_name),
            " ".join(meaningful_spec),
            " ".join((*meaningful_name, *meaningful_spec)),
            " ".join((*meaningful_code, *meaningful_name, *meaningful_spec)),
            " ".join((*meaningful_name, *meaningful_spec, *meaningful_other)),
            " ".join(attribute_values),
        )
    )
    for name in meaningful_name:
        for spec in meaningful_spec:
            alias_values.append(f"{name} {spec}")

    compact = _compact_values(
        (*meaningful_name, *meaningful_spec, *meaningful_code, *meaningful_other)
    )
    query_text = " ".join(compact) if compact else " ".join(meaningful_exact)
    query_text = _normalized_text(query_text)
    return _CandidateQuery(
        text=query_text,
        exact_values=meaningful_exact,
        alias_values=_nonblank_unique(alias_values),
        name_values=meaningful_name,
        spec_values=meaningful_spec,
        code_values=meaningful_code,
        other_values=meaningful_other,
    )


def _unique_items(items: Iterable[CatalogItem]) -> tuple[CatalogItem, ...]:
    result: list[CatalogItem] = []
    seen: set[str] = set()
    for item in items:
        key = _fold(item.part_no)
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return tuple(result)


def _exact_part_no_result(
    query_text: str,
    values: tuple[str, ...],
    catalog: Catalog,
) -> MatchResult | None:
    found: list[CatalogItem] = []
    for value in values:
        item = catalog.get(value)
        if item is not None:
            found.append(item)
    unique = _unique_items(found)
    if not unique:
        return None
    if len(unique) == 1:
        match = CatalogMatch(
            unique[0],
            _MAX_SCORE,
            MatchConfidence.EXACT,
            "Khớp chính xác mã hàng catalog",
        )
        return MatchResult(MatchStatus.EXACT, query_text, match, (match,))
    matches = tuple(
        CatalogMatch(
            item,
            _MAX_SCORE,
            MatchConfidence.EXACT,
            "Nhiều mã hàng khớp chính xác trong catalog",
        )
        for item in unique
    )
    return MatchResult(MatchStatus.AMBIGUOUS, query_text, matches[0], matches)


def _exact_alias_result(
    query_text: str,
    values: tuple[str, ...],
    catalog: Catalog,
) -> MatchResult | None:
    found: list[tuple[str, CatalogItem]] = []
    for value in values:
        for item in catalog.find_by_alias(value):
            found.append((value, item))
    unique = _unique_items(item for _, item in found)
    if not unique:
        return None
    alias = found[0][0]
    if len(unique) == 1:
        match = CatalogMatch(
            unique[0],
            _MAX_SCORE,
            MatchConfidence.EXACT,
            f"Khớp chính xác qua bí danh '{alias}'",
        )
        return MatchResult(MatchStatus.EXACT, query_text, match, (match,))
    matches = tuple(
        CatalogMatch(
            item,
            _MAX_SCORE,
            MatchConfidence.EXACT,
            f"Nhiều mục khớp chính xác qua bí danh '{alias}'",
        )
        for item in unique
    )
    return MatchResult(MatchStatus.AMBIGUOUS, query_text, matches[0], matches)


def _classify_status(
    ranked: list[CatalogMatch],
    ambiguous_threshold: float,
) -> MatchStatus:
    if not ranked:
        return MatchStatus.NO_MATCH
    top_score = ranked[0].score
    if len(ranked) == 1:
        return (
            MatchStatus.EXACT
            if top_score >= _MIN_EXACT_FUZZY_SCORE
            else MatchStatus.AMBIGUOUS
        )
    if (
        top_score >= _MIN_EXACT_FUZZY_SCORE
        and top_score - ranked[1].score > ambiguous_threshold
    ):
        return MatchStatus.EXACT
    return MatchStatus.AMBIGUOUS


def _fuzzy_rank(
    query_text: str,
    scorer: Callable[[CatalogItem], float],
    catalog: Catalog,
    *,
    top_k: int,
    min_score: float,
    ambiguous_threshold: float,
) -> MatchResult:
    ranked: list[CatalogMatch] = []
    for item in catalog.items:
        raw_score = float(scorer(item))
        if not isfinite(raw_score):
            continue
        score = round(min(_MAX_SCORE, max(0.0, raw_score)), 2)
        if score <= 0.0 or score < min_score:
            continue
        ranked.append(
            CatalogMatch(
                item=item,
                score=score,
                confidence=MatchConfidence.from_score(score),
                reason=f"So khớp tương đồng chuỗi ({score:.0f}%)",
            )
        )

    ranked.sort(
        key=lambda match: (
            -match.score,
            match.item.part_no.casefold(),
            match.item.name.casefold(),
        )
    )
    if not ranked:
        return MatchResult(MatchStatus.NO_MATCH, query_text, None, ())
    status = _classify_status(ranked, ambiguous_threshold)
    return MatchResult(status, query_text, ranked[0], tuple(ranked[:top_k]))


def _validate_catalog(catalog: Catalog) -> None:
    if not isinstance(catalog, Catalog):
        raise TypeError("catalog must be a Catalog")


def _validate_options(
    top_k: int,
    min_score: float,
    ambiguous_threshold: float,
) -> None:
    if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
        raise ValueError("top_k must be a positive integer")
    for name, value in (
        ("min_score", min_score),
        ("ambiguous_threshold", ambiguous_threshold),
    ):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise TypeError(f"{name} must be a real number")
        number = float(value)
        if not isfinite(number) or not 0.0 <= number <= _MAX_SCORE:
            raise ValueError(f"{name} must be finite and between 0 and 100")


def match_query(
    query: str,
    catalog: Catalog,
    top_k: int = 5,
    min_score: float = 50.0,
    ambiguous_threshold: float = 10.0,
) -> MatchResult:
    """Match a free-text query against exact part numbers, aliases, then fuzzy text."""
    if not isinstance(query, str):
        raise TypeError("query must be text")
    _validate_catalog(catalog)
    _validate_options(top_k, min_score, ambiguous_threshold)

    query_text = _normalized_text(query)
    if not query_text:
        return MatchResult(MatchStatus.NO_MATCH, query_text, None, ())

    exact = _exact_part_no_result(query_text, (query_text,), catalog)
    if exact is not None:
        return exact
    alias = _exact_alias_result(query_text, (query_text,), catalog)
    if alias is not None:
        return alias

    return _fuzzy_rank(
        query_text,
        lambda item: _text_score(query_text, item),
        catalog,
        top_k=top_k,
        min_score=min_score,
        ambiguous_threshold=ambiguous_threshold,
    )


def match_candidate(
    candidate: DeviceCandidate,
    catalog: Catalog,
    top_k: int = 5,
    min_score: float = 50.0,
    ambiguous_threshold: float = 10.0,
) -> MatchResult:
    """Match one pending candidate using all useful fields and CAD attributes."""
    if not isinstance(candidate, DeviceCandidate):
        raise TypeError("candidate must be a DeviceCandidate")
    _validate_catalog(catalog)
    _validate_options(top_k, min_score, ambiguous_threshold)

    query = _build_candidate_query(candidate)
    if not query.text:
        return MatchResult(MatchStatus.NO_MATCH, query.text, None, ())

    exact = _exact_part_no_result(query.text, query.exact_values, catalog)
    if exact is not None:
        return exact
    alias = _exact_alias_result(query.text, query.alias_values, catalog)
    if alias is not None:
        return alias

    return _fuzzy_rank(
        query.text,
        lambda item: _candidate_item_score(query, item),
        catalog,
        top_k=top_k,
        min_score=min_score,
        ambiguous_threshold=ambiguous_threshold,
    )


def match_candidates(
    candidates: Iterable[DeviceCandidate],
    catalog: Catalog,
    top_k: int = 5,
    min_score: float = 50.0,
    ambiguous_threshold: float = 10.0,
) -> tuple[MatchResult, ...]:
    """Match candidates in input order without changing their pending review state."""
    _validate_catalog(catalog)
    _validate_options(top_k, min_score, ambiguous_threshold)
    if isinstance(candidates, (str, bytes)):
        raise TypeError("candidates must be an iterable of DeviceCandidate objects")
    try:
        iterator = iter(candidates)
    except TypeError:
        raise TypeError(
            "candidates must be an iterable of DeviceCandidate objects"
        ) from None
    return tuple(
        match_candidate(candidate, catalog, top_k, min_score, ambiguous_threshold)
        for candidate in iterator
    )


__all__ = [
    "CatalogMatch",
    "MatchConfidence",
    "MatchResult",
    "MatchStatus",
    "match_candidate",
    "match_candidates",
    "match_query",
]
