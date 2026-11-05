"""Versioned reader limits and a conservative gate for unresolved import issues."""

from collections import Counter
from dataclasses import dataclass
from enum import StrEnum

READER_SCOPE_ID = "dxf-modelspace-v1"


@dataclass(frozen=True)
class ReaderCapability:
    feature: str
    level: str
    description: str


READER_CAPABILITIES = (
    ReaderCapability("ascii_dxf", "supported", "Read declared encoding; UTF-8 from R2007."),
    ReaderCapability("modelspace_sources", "supported", "Top-level INSERT/ATTRIB, TEXT, MTEXT."),
    ReaderCapability("block_insert", "limited", "Keep parent and attached ATTRIB, no expansion."),
    ReaderCapability("nested_blocks", "unsupported", "Report nested INSERT; never infer counts."),
    ReaderCapability("minsert", "unsupported", "Keep one source and report unexpanded array."),
    ReaderCapability("xref", "unsupported", "Do not load external drawings."),
    ReaderCapability("paperspace", "unsupported", "Report populated layouts without extraction."),
    ReaderCapability("embedded_attribute_mtext", "unsupported", "Report embedded MTEXT."),
    ReaderCapability("dwg_binary_dxf", "unsupported", "Reject at file boundary."),
    ReaderCapability("legacy_fonts_dynamic_blocks", "unsupported",
                     "No font conversion or dynamic evaluation; not all such cases are detected."),
)

_ACTIONS = {
    "missing_block": "Restore the block definition in the source and re-export DXF.",
    "nested_insert_not_expanded": "Choose a flat supported source or implement nested traversal.",
    "block_content_not_read": "Inspect block contents and choose a supported source representation.",
    "minsert_not_expanded": "Provide separate supported occurrences or implement array expansion.",
    "xref_not_read": "Provide a self-contained supported drawing; Xref files are not loaded.",
    "attribute_mtext_not_read": "Provide supported plain attributes or implement embedded MTEXT.",
    "unsupported_entity": "Inspect this entity type before declaring the import complete.",
    "invalid_source": "Correct the source data and import again; retain the issue until resolved.",
    "paperspace_not_read": "Provide the selected data in Modelspace or implement layout reading.",
}


@dataclass(frozen=True)
class ReadIssue:
    code: str
    message: str
    handle: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.code, str) or not self.code.strip():
            raise ValueError("Issue code must be nonblank text")
        if not isinstance(self.message, str) or not self.message.strip():
            raise ValueError("Issue message must be nonblank text")

    @property
    def action(self) -> str:
        return _ACTIONS.get(self.code, "Investigate this unknown import issue before proceeding.")


class ImportStatus(StrEnum):
    NO_KNOWN_BLOCKERS = "no_known_blockers"
    BLOCKED = "blocked"


class ImportBlockedError(Exception):
    """Known or unknown unresolved import issues prevent supported processing."""


@dataclass(frozen=True)
class ImportAssessment:
    """An import gate, not device approval or a guarantee that all CAD is understood."""

    issues: tuple[ReadIssue, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.issues, (tuple, list)):
            raise TypeError("Import issues must be a tuple or list of ReadIssue objects")
        issues = tuple(self.issues)
        if any(not isinstance(issue, ReadIssue) for issue in issues):
            raise TypeError("Import issues must be ReadIssue objects")
        object.__setattr__(self, "issues", issues)

    @property
    def status(self) -> ImportStatus:
        return ImportStatus.BLOCKED if self.issues else ImportStatus.NO_KNOWN_BLOCKERS

    @property
    def issue_counts(self) -> tuple[tuple[str, int], ...]:
        return tuple(sorted(Counter(issue.code for issue in self.issues).items()))

    def require_no_blockers(self) -> None:
        if self.issues:
            codes = ", ".join(code for code, _ in self.issue_counts)
            raise ImportBlockedError(f"Unresolved import issues: {codes}")
