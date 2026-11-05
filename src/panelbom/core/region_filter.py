"""Select immutable CAD evidence by an explicit world-space XY rectangle."""

from dataclasses import dataclass
from math import isfinite

from panelbom.core.dxf_reader import DxfReadResult, ReadIssue
from panelbom.core.models import DrawingRevision, SourceReference, SourceRole
from panelbom.core.read_support import ImportAssessment


@dataclass(frozen=True)
class Rectangle:
    """An ordered, nonzero-area WCS rectangle; edges are included exactly."""

    xmin: float
    ymin: float
    xmax: float
    ymax: float

    def __post_init__(self) -> None:
        for value in (self.xmin, self.ymin, self.xmax, self.ymax):
            try:
                valid = (not isinstance(value, bool)
                         and isinstance(value, (int, float)) and isfinite(value))
            except OverflowError:
                valid = False
            if not valid:
                raise ValueError("Rectangle coordinates must be finite real numbers")
        if self.xmin >= self.xmax or self.ymin >= self.ymax:
            raise ValueError("Rectangle bounds must be ordered and have positive width and height")


@dataclass(frozen=True)
class PanelRegion:
    """A declared panel region tied to a particular drawing content revision."""

    region_id: str
    panel_id: str
    drawing: DrawingRevision
    bounds: Rectangle
    role: SourceRole
    layers: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        for name in ("region_id", "panel_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be nonblank text")
        if not isinstance(self.drawing, DrawingRevision):
            raise TypeError("drawing must be a DrawingRevision")
        if not isinstance(self.bounds, Rectangle):
            raise TypeError("bounds must be a Rectangle")
        if not isinstance(self.role, SourceRole):
            raise TypeError("role must be a SourceRole")
        if self.layers is not None:
            if isinstance(self.layers, (str, bytes)):
                raise TypeError("layers must be a collection of names, not text")
            layers = tuple(self.layers)
            if not layers or any(not isinstance(v, str) or not v.strip() for v in layers):
                raise ValueError("layers must be None or contain nonblank layer names")
            object.__setattr__(self, "layers", layers)


@dataclass(frozen=True)
class RegionSelection:
    region: PanelRegion
    sources: tuple[SourceReference, ...]
    read_issues: tuple[ReadIssue, ...]

    @property
    def support(self) -> ImportAssessment:
        return ImportAssessment(self.read_issues)


def select_region(result: DxfReadResult, region: PanelRegion) -> RegionSelection:
    """Select by anchor XY and exact layer names, retaining all import issues.

    Selection preserves order and source objects. It neither changes role on
    evidence nor creates device candidates, quantities, or approval.
    """
    if not isinstance(result, DxfReadResult) or not isinstance(region, PanelRegion):
        raise TypeError("Expected DxfReadResult and PanelRegion")
    if result.drawing.sha256 != region.drawing.sha256:
        raise ValueError("Region belongs to a different drawing revision")
    selected = []
    seen = set()
    bounds = region.bounds
    for source in result.sources:
        if source.drawing.sha256 != result.drawing.sha256:
            raise ValueError("Read result contains evidence from a different drawing revision")
        if source.source_key in seen:
            raise ValueError("Read result contains duplicate source identities")
        seen.add(source.source_key)
        x, y, _ = source.position
        if (bounds.xmin <= x <= bounds.xmax and bounds.ymin <= y <= bounds.ymax
                and (region.layers is None or source.layer in region.layers)):
            selected.append(source)
    return RegionSelection(region, tuple(selected), tuple(result.issues))
