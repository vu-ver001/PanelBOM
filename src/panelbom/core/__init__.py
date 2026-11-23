"""Business logic independent of Qt."""

from panelbom.core.bom_builder import BomBuildResult, BomLine, build_bom
from panelbom.core.candidate_extractor import (
    KNOWN_ATTRIBUTE_TAGS,
    CandidateExtractionResult,
    IgnoredSource,
    extract_candidates,
)
from panelbom.core.catalog_io import (
    Catalog,
    CatalogDuplicateError,
    CatalogEmptyError,
    CatalogError,
    CatalogFileNotFoundError,
    CatalogFormatError,
    CatalogItem,
    CatalogRowError,
    load_catalog,
    load_catalog_from_csv,
    load_catalog_from_excel,
)
from panelbom.core.excel_exporter import (
    ExcelExportError,
    ExcelExportResult,
    export_bom_to_excel,
)
from panelbom.core.matching import (
    CatalogMatch,
    MatchConfidence,
    MatchResult,
    MatchStatus,
    match_candidate,
    match_candidates,
    match_query,
)

__all__ = [
    "BomBuildResult",
    "BomLine",
    "CandidateExtractionResult",
    "Catalog",
    "CatalogDuplicateError",
    "CatalogEmptyError",
    "CatalogError",
    "CatalogFileNotFoundError",
    "CatalogFormatError",
    "CatalogItem",
    "CatalogMatch",
    "CatalogRowError",
    "ExcelExportError",
    "ExcelExportResult",
    "IgnoredSource",
    "KNOWN_ATTRIBUTE_TAGS",
    "MatchConfidence",
    "MatchResult",
    "MatchStatus",
    "build_bom",
    "export_bom_to_excel",
    "extract_candidates",
    "load_catalog",
    "load_catalog_from_csv",
    "load_catalog_from_excel",
    "match_candidate",
    "match_candidates",
    "match_query",
]
