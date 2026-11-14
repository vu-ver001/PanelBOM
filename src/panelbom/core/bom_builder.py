"""Aggregate confirmed review snapshots into a traceable BOM."""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from panelbom.core.models import ConfirmedDevice, DeviceCandidate, ExcludedDevice

ReviewItem = DeviceCandidate | ConfirmedDevice | ExcludedDevice
AggregationKey = tuple[str, str, str, str, str]
VariantKey = tuple[str, str, str]


def _required_text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be nonblank text")
    return value


def _positive_decimal(value: object, field: str) -> Decimal:
    if not isinstance(value, Decimal):
        raise TypeError(f"{field} must be a Decimal")
    if not value.is_finite() or value <= 0:
        raise ValueError(f"{field} must be finite and greater than zero")
    return value


def _quantity_of(item: ConfirmedDevice) -> Decimal:
    quantity = item.candidate.details.quantity
    if quantity is None:
        raise ValueError("Confirmed devices must have a quantity")
    return quantity


def _aggregation_key(item: ConfirmedDevice) -> AggregationKey:
    details = item.candidate.details
    return (
        item.candidate.panel_id,
        details.product_code,
        details.specification,
        details.unit,
        details.name,
    )


@dataclass(frozen=True)
class BomLine:
    """One aggregated BOM line with every confirmed contribution retained."""

    panel_id: str
    name: str
    product_code: str
    specification: str
    unit: str
    quantity: Decimal
    contributions: tuple[ConfirmedDevice, ...]

    def __post_init__(self) -> None:
        for field in ("panel_id", "name", "product_code", "specification", "unit"):
            _required_text(getattr(self, field), field)
        _positive_decimal(self.quantity, "quantity")
        if isinstance(self.contributions, (str, bytes)):
            raise TypeError("contributions must be a collection of confirmed devices")
        contributions = tuple(self.contributions)
        if not contributions:
            raise ValueError("contributions must not be empty")
        if any(not isinstance(item, ConfirmedDevice) for item in contributions):
            raise TypeError("contributions must contain ConfirmedDevice objects")

        quantities = []
        for item in contributions:
            candidate = item.candidate
            details = candidate.details
            if candidate.panel_id != self.panel_id:
                raise ValueError("contributions must match panel_id")
            if (
                details.name,
                details.product_code,
                details.specification,
                details.unit,
            ) != (self.name, self.product_code, self.specification, self.unit):
                raise ValueError("contributions must match aggregation fields")
            quantities.append(_quantity_of(item))

        if sum(quantities, Decimal("0")) != self.quantity:
            raise ValueError("quantity must equal the exact sum of contributions")
        object.__setattr__(self, "contributions", contributions)

    @property
    def aggregation_key(self) -> AggregationKey:
        return (
            self.panel_id,
            self.product_code,
            self.specification,
            self.unit,
            self.name,
        )


@dataclass(frozen=True)
class BomBuildResult:
    """BOM lines plus review-state counts and product-code conflicts."""

    lines: tuple[BomLine, ...]
    total_items: int
    is_final: bool
    pending_count: int
    excluded_count: int
    conflicts: tuple[str, ...]

    def __post_init__(self) -> None:
        lines = tuple(self.lines)
        conflicts = tuple(self.conflicts)
        if any(not isinstance(line, BomLine) for line in lines):
            raise TypeError("lines must contain BomLine objects")
        if any(not isinstance(message, str) or not message.strip() for message in conflicts):
            raise ValueError("conflicts must contain nonblank text")
        for field in ("total_items", "pending_count", "excluded_count"):
            value = getattr(self, field)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{field} must be a nonnegative integer")
        if not isinstance(self.is_final, bool):
            raise TypeError("is_final must be a boolean")
        if self.total_items != sum(len(line.contributions) for line in lines):
            raise ValueError("total_items must equal the number of contributions")
        if self.is_final != (self.pending_count == 0):
            raise ValueError("is_final must be true exactly when pending_count is zero")
        object.__setattr__(self, "lines", lines)
        object.__setattr__(self, "conflicts", conflicts)

    @property
    def total_quantity(self) -> Decimal:
        """Exact sum of line quantities, useful for a later export preview."""
        return sum((line.quantity for line in self.lines), Decimal("0"))


def build_bom(
    items: Iterable[ReviewItem], panel_id: str | None = None
) -> BomBuildResult:
    """Aggregate confirmed items by exact panel, code, specification, unit, and name.

    Pending items and excluded items never contribute quantity. Lines retain the
    order of their first confirmed occurrence; conflict messages are sorted by
    panel and product code for deterministic output.
    """
    if isinstance(items, (str, bytes)):
        raise TypeError("items must be a collection of review items, not text")
    if panel_id is not None:
        if not isinstance(panel_id, str):
            raise TypeError("panel_id must be text or None")
        if not panel_id.strip():
            raise ValueError("panel_id must not be blank")

    snapshot = tuple(items)
    if any(
        not isinstance(item, (DeviceCandidate, ConfirmedDevice, ExcludedDevice))
        for item in snapshot
    ):
        raise TypeError(
            "items must contain DeviceCandidate, ConfirmedDevice, or ExcludedDevice"
        )

    groups: dict[AggregationKey, list[ConfirmedDevice]] = {}
    variants: dict[tuple[str, str], dict[VariantKey, list[str]]] = {}
    pending_count = 0
    excluded_count = 0

    for item in snapshot:
        item_panel_id = (
            item.panel_id if isinstance(item, DeviceCandidate) else item.candidate.panel_id
        )
        if panel_id is not None and item_panel_id != panel_id:
            continue
        if isinstance(item, DeviceCandidate):
            pending_count += 1
            continue
        if isinstance(item, ExcludedDevice):
            excluded_count += 1
            continue

        candidate = item.candidate
        details = candidate.details
        key = _aggregation_key(item)
        groups.setdefault(key, []).append(item)
        variant_map = variants.setdefault(
            (candidate.panel_id, details.product_code), {}
        )
        variant_map.setdefault(
            (details.name, details.specification, details.unit), []
        ).append(candidate.source.handle)

    lines = []
    for key, contributions in groups.items():
        panel, product_code, specification, unit, name = key
        quantity = sum(
            (_quantity_of(item) for item in contributions), Decimal("0")
        )
        lines.append(
            BomLine(
                panel_id=panel,
                name=name,
                product_code=product_code,
                specification=specification,
                unit=unit,
                quantity=quantity,
                contributions=tuple(contributions),
            )
        )

    conflicts = []
    for panel, product_code in sorted(variants):
        variant_map = variants[(panel, product_code)]
        if len(variant_map) <= 1:
            continue
        details_text = []
        for variant in sorted(variant_map):
            name, specification, unit = variant
            handles = ", ".join(sorted(variant_map[variant]))
            details_text.append(f"{name} / {specification} / {unit} (handles: {handles})")
        conflicts.append(
            f"Product code conflict in panel {panel!r} for {product_code!r}: "
            f"{len(variant_map)} variants; " + "; ".join(details_text)
        )

    return BomBuildResult(
        lines=tuple(lines),
        total_items=sum(len(line.contributions) for line in lines),
        is_final=pending_count == 0,
        pending_count=pending_count,
        excluded_count=excluded_count,
        conflicts=tuple(conflicts),
    )


__all__ = ["BomBuildResult", "BomLine", "build_bom"]
