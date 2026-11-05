"""Immutable CAD evidence and explicit device review outcomes, independent of Qt."""

import re
from dataclasses import dataclass, replace
from decimal import Decimal
from enum import StrEnum
from math import isfinite
from typing import ClassVar


class CadEntityType(StrEnum):
    INSERT = "INSERT"
    TEXT = "TEXT"
    MTEXT = "MTEXT"


class SourceRole(StrEnum):
    PRIMARY = "primary"
    COMPARISON = "comparison"


class ReviewStatus(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    EXCLUDED = "excluded"


def _text(value: str, field: str, *, required: bool = False) -> None:
    if not isinstance(value, str):
        raise TypeError(f"{field} must be text")
    if required and not value.strip():
        raise ValueError(f"{field} must not be blank")


def _handle(value: str) -> str:
    if not isinstance(value, str) or re.fullmatch(r"[0-9A-Fa-f]+", value) is None:
        raise ValueError("CAD handle must be nonempty hexadecimal text")
    return value.upper()


@dataclass(frozen=True)
class DrawingRevision:
    """Display name and content fingerprint; paths are not part of source identity."""

    name: str
    sha256: str

    def __post_init__(self) -> None:
        _text(self.name, "drawing name", required=True)
        if not isinstance(self.sha256, str) or re.fullmatch(
            r"[0-9A-Fa-f]{64}", self.sha256
        ) is None:
            raise ValueError("sha256 must contain exactly 64 hexadecimal characters")
        object.__setattr__(self, "sha256", self.sha256.lower())


@dataclass(frozen=True)
class RawAttribute:
    """Preserve raw tag/text, including empty values and duplicate tags."""

    tag: str
    text: str

    def __post_init__(self) -> None:
        _text(self.tag, "attribute tag")
        _text(self.text, "attribute text")


@dataclass(frozen=True)
class SourceReference:
    """One CAD occurrence, with world-space anchor and unmodified raw content.

    insertion_path is reserved for enclosing INSERT handles/array instance keys.
    Merely storing a path does not implement nested block or array traversal.
    """

    drawing: DrawingRevision
    handle: str
    entity_type: CadEntityType
    layer: str
    position: tuple[float, float, float]
    raw_text: str = ""
    attributes: tuple[RawAttribute, ...] = ()
    block_name: str | None = None
    insertion_path: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.drawing, DrawingRevision):
            raise TypeError("drawing must be a DrawingRevision")
        if not isinstance(self.entity_type, CadEntityType):
            raise TypeError("entity_type must be a CadEntityType")
        _text(self.layer, "layer", required=True)
        _text(self.raw_text, "raw_text")
        object.__setattr__(self, "handle", _handle(self.handle))
        point = tuple(self.position)
        if len(point) != 3 or any(
            isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(v)
            for v in point
        ):
            raise ValueError("position must contain three finite real coordinates")
        object.__setattr__(self, "position", point)
        attributes = tuple(self.attributes)
        if any(not isinstance(a, RawAttribute) for a in attributes):
            raise TypeError("attributes must contain RawAttribute objects")
        object.__setattr__(self, "attributes", attributes)
        if isinstance(self.insertion_path, (str, bytes)):
            raise TypeError("insertion_path must be a collection of occurrence keys, not text")
        path = tuple(self.insertion_path)
        if any(not isinstance(part, str) or not part.strip() for part in path):
            raise ValueError("insertion_path must contain nonblank occurrence keys")
        object.__setattr__(self, "insertion_path", path)
        if self.entity_type is CadEntityType.INSERT:
            _text(self.block_name, "block_name", required=True)
        elif self.block_name is not None:
            raise ValueError("block_name is only applicable to INSERT")

    @property
    def source_key(self) -> tuple[str, tuple[str, ...], str]:
        return self.drawing.sha256, self.insertion_path, self.handle


@dataclass(frozen=True)
class DeviceDetails:
    """Editable proposal; missing values are allowed until explicit confirmation.

    Decimal quantities avoid rounding; positivity alone is checked here. Rules
    about integer counts or unit-specific precision belong to later validation.
    """

    name: str = ""
    product_code: str = ""
    specification: str = ""
    unit: str = ""
    quantity: Decimal | None = None

    def __post_init__(self) -> None:
        for field in ("name", "product_code", "specification", "unit"):
            _text(getattr(self, field), field)
        if self.quantity is not None:
            if not isinstance(self.quantity, Decimal):
                raise TypeError("quantity must be Decimal or None")
            if not self.quantity.is_finite() or self.quantity <= 0:
                raise ValueError("quantity must be finite and greater than zero")

    @property
    def missing_fields(self) -> tuple[str, ...]:
        missing = tuple(
            field for field in ("name", "product_code", "specification", "unit")
            if not getattr(self, field).strip()
        )
        return missing + (("quantity",) if self.quantity is None else ())


@dataclass(frozen=True)
class DeviceCandidate:
    """A suggestion with source evidence; complete data still remains pending."""

    candidate_id: str
    panel_id: str
    source: SourceReference
    source_role: SourceRole
    details: DeviceDetails
    status: ClassVar[ReviewStatus] = ReviewStatus.PENDING

    def __post_init__(self) -> None:
        _text(self.candidate_id, "candidate_id", required=True)
        _text(self.panel_id, "panel_id", required=True)
        if not isinstance(self.source, SourceReference):
            raise TypeError("source must be a SourceReference")
        if not isinstance(self.source_role, SourceRole):
            raise TypeError("source_role must be a SourceRole")
        if not isinstance(self.details, DeviceDetails):
            raise TypeError("details must be DeviceDetails")

    def revise(self, details: DeviceDetails) -> "DeviceCandidate":
        return replace(self, details=details)

    def confirm(self, *, reviewed_by: str, quantity_evidence: str) -> "ConfirmedDevice":
        return ConfirmedDevice(self, reviewed_by, quantity_evidence)

    def exclude(self, *, reviewed_by: str, reason: str) -> "ExcludedDevice":
        return ExcludedDevice(self, reviewed_by, reason)


@dataclass(frozen=True)
class ConfirmedDevice:
    """A reviewed snapshot; revision creates a pending candidate, not approval."""

    candidate: DeviceCandidate
    reviewed_by: str
    quantity_evidence: str
    status: ClassVar[ReviewStatus] = ReviewStatus.CONFIRMED

    def __post_init__(self) -> None:
        if not isinstance(self.candidate, DeviceCandidate):
            raise TypeError("candidate must be a DeviceCandidate")
        _text(self.reviewed_by, "reviewed_by", required=True)
        _text(self.quantity_evidence, "quantity_evidence", required=True)
        if self.candidate.source_role is not SourceRole.PRIMARY:
            raise ValueError("Comparison sources cannot contribute confirmed quantities")
        if self.candidate.details.missing_fields:
            raise ValueError("Cannot confirm missing fields: " + ", ".join(
                self.candidate.details.missing_fields
            ))

    def revise(self, details: DeviceDetails) -> DeviceCandidate:
        return self.candidate.revise(details)


@dataclass(frozen=True)
class ExcludedDevice:
    """An explicit exclusion with reviewer and reason; raw evidence stays intact."""

    candidate: DeviceCandidate
    reviewed_by: str
    reason: str
    status: ClassVar[ReviewStatus] = ReviewStatus.EXCLUDED

    def __post_init__(self) -> None:
        if not isinstance(self.candidate, DeviceCandidate):
            raise TypeError("candidate must be a DeviceCandidate")
        _text(self.reviewed_by, "reviewed_by", required=True)
        _text(self.reason, "reason", required=True)

    def revise(self, details: DeviceDetails) -> DeviceCandidate:
        return self.candidate.revise(details)
