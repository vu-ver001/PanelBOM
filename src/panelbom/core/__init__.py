"""Business logic independent of Qt."""

from panelbom.core.bom_builder import BomBuildResult, BomLine, build_bom
from panelbom.core.candidate_extractor import (
    KNOWN_ATTRIBUTE_TAGS,
    CandidateExtractionResult,
    IgnoredSource,
    extract_candidates,
)

__all__ = [
    "BomBuildResult",
    "BomLine",
    "CandidateExtractionResult",
    "IgnoredSource",
    "KNOWN_ATTRIBUTE_TAGS",
    "build_bom",
    "extract_candidates",
]
