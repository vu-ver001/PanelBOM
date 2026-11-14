"""Create pending candidates only from the known INSERT attribute template."""

from dataclasses import dataclass
from decimal import Decimal

from panelbom.core.models import (
    CadEntityType,
    DeviceCandidate,
    DeviceDetails,
    SourceReference,
)
from panelbom.core.region_filter import PanelRegion, RegionSelection

KNOWN_ATTRIBUTE_TAGS = ("TAG", "DEVICE", "POLES", "RATING", "CODE", "UNIT")


@dataclass(frozen=True)
class IgnoredSource:
    """A selected source that was not converted, with an explicit reason."""

    source: SourceReference
    reason: str

    def __post_init__(self) -> None:
        if not isinstance(self.source, SourceReference):
            raise TypeError("source must be a SourceReference")
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("reason must be nonblank text")


@dataclass(frozen=True)
class CandidateExtractionResult:
    """Candidates and non-device sources in their original selection order."""

    candidates: tuple[DeviceCandidate, ...]
    ignored_sources: tuple[IgnoredSource, ...]

    def __post_init__(self) -> None:
        for name in ("candidates", "ignored_sources"):
            values = getattr(self, name)
            if not isinstance(values, (tuple, list)):
                raise TypeError(f"{name} must be a tuple or list")
            snapshot = tuple(values)
            object.__setattr__(self, name, snapshot)
        if any(not isinstance(item, DeviceCandidate) for item in self.candidates):
            raise TypeError("candidates must contain DeviceCandidate objects")
        if any(not isinstance(item, IgnoredSource) for item in self.ignored_sources):
            raise TypeError("ignored_sources must contain IgnoredSource objects")


def _attributes(
    source: SourceReference,
) -> tuple[dict[str, str], tuple[str, ...]]:
    """Return normalized tag values and duplicate known tags without losing originals."""
    values: dict[str, str] = {}
    duplicates: set[str] = set()
    for attribute in source.attributes:
        tag = attribute.tag.strip().upper()
        if tag in values and tag in KNOWN_ATTRIBUTE_TAGS:
            duplicates.add(tag)
        else:
            values.setdefault(tag, attribute.text)
    return values, tuple(sorted(duplicates))


def _details(values: dict[str, str]) -> DeviceDetails:
    poles = values["POLES"].strip()
    rating = values["RATING"].strip()
    # A missing RATING means the specification is missing; POLES alone is not
    # enough to describe the device and must not bypass the confirmation gate.
    specification = f"{poles} {rating}".strip() if rating else ""
    return DeviceDetails(
        name=values["DEVICE"].strip(),
        product_code=values["CODE"].strip(),
        specification=specification,
        unit=values["UNIT"].strip(),
        quantity=Decimal("1"),
    )


def _extract_source(
    source: SourceReference, region: PanelRegion
) -> tuple[DeviceCandidate | None, IgnoredSource | None]:
    if source.entity_type is not CadEntityType.INSERT:
        return None, IgnoredSource(
            source,
            f"{source.entity_type.value} is not an INSERT block; "
            "free text is never parsed as a device.",
        )

    values, duplicates = _attributes(source)
    missing = tuple(tag for tag in KNOWN_ATTRIBUTE_TAGS if tag not in values)
    problems = []
    if missing:
        problems.append("missing tags: " + ", ".join(missing))
    if duplicates:
        problems.append("duplicate tags: " + ", ".join(duplicates))
    if problems:
        return None, IgnoredSource(
            source,
            "INSERT does not match the known attribute template: "
            + "; ".join(problems),
        )

    return DeviceCandidate(
        candidate_id=f"{region.panel_id}:{source.handle}",
        panel_id=region.panel_id,
        source=source,
        source_role=region.role,
        details=_details(values),
    ), None


def extract_candidates(selection: RegionSelection) -> CandidateExtractionResult:
    """Convert a blocker-free region selection into pending device candidates.

    Import issues are checked before any source is interpreted. Sources outside
    the known template are reported in ignored_sources rather than dropped.
    """
    if not isinstance(selection, RegionSelection):
        raise TypeError("Expected a RegionSelection")
    selection.support.require_no_blockers()
    if any(not isinstance(source, SourceReference) for source in selection.sources):
        raise TypeError("Selection sources must be SourceReference objects")

    candidates = []
    ignored = []
    for source in selection.sources:
        candidate, ignored_source = _extract_source(source, selection.region)
        if candidate is not None:
            candidates.append(candidate)
        if ignored_source is not None:
            ignored.append(ignored_source)
    return CandidateExtractionResult(tuple(candidates), tuple(ignored))


__all__ = [
    "CandidateExtractionResult",
    "IgnoredSource",
    "KNOWN_ATTRIBUTE_TAGS",
    "extract_candidates",
]
