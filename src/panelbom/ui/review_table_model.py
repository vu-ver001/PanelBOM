"""Qt table model for pending, confirmed, and excluded review items."""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from typing import TypeAlias

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QObject, Qt, Signal

from panelbom.core.models import (
    ConfirmedDevice,
    DeviceCandidate,
    DeviceDetails,
    ExcludedDevice,
    ReviewStatus,
    SourceReference,
    SourceRole,
)

ReviewItem: TypeAlias = DeviceCandidate | ConfirmedDevice | ExcludedDevice

COLUMN_HEADERS = (
    "TAG",
    "Handle",
    "Tên thiết bị",
    "Mã hàng",
    "Thông số",
    "Đơn vị",
    "Số lượng",
    "Trạng thái",
    "Vai trò nguồn",
)
EDITABLE_COLUMNS = frozenset({2, 3, 4, 5, 6})
TAG_COLUMN = 0
QUANTITY_COLUMN = 6
STATUS_COLUMN = 7
ROLE_COLUMN = 8

_TEXT_FIELDS = {
    2: "name",
    3: "product_code",
    4: "specification",
    5: "unit",
}
_FIELD_LABELS = {
    "name": "tên thiết bị",
    "product_code": "mã hàng",
    "specification": "thông số",
    "unit": "đơn vị",
    "quantity": "số lượng",
}


@dataclass(frozen=True)
class ReviewCounts:
    """Summary for the review page; missing fields count pending items only."""

    total: int
    pending: int
    confirmed: int
    excluded: int
    missing_fields: int

    @property
    def missing(self) -> int:
        return self.missing_fields


def _status(item: ReviewItem) -> ReviewStatus:
    if isinstance(item, DeviceCandidate):
        return ReviewStatus.PENDING
    return item.status


def _candidate(item: ReviewItem) -> DeviceCandidate:
    return item if isinstance(item, DeviceCandidate) else item.candidate


def _tag(source: SourceReference) -> str:
    for attribute in source.attributes:
        if attribute.tag.strip().upper() == "TAG":
            return attribute.text.strip()
    return ""


def _format_quantity(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def _parse_quantity(value: object) -> Decimal:
    try:
        quantity = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as error:
        raise ValueError("Số lượng phải là một số dương.") from error
    if not quantity.is_finite() or quantity <= 0:
        raise ValueError("Số lượng phải là một số dương.")
    return quantity


def _required_text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} không được để trống.")
    return value.strip()


class ReviewTableModel(QAbstractTableModel):
    """Expose review snapshots without mutating the immutable core models."""

    statsChanged = Signal()
    operationRejected = Signal(str)

    def __init__(
        self, items: Iterable[ReviewItem] = (), parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self._items: list[ReviewItem] = self._validated_items(items)

    @staticmethod
    def _validated_items(items: Iterable[ReviewItem]) -> list[ReviewItem]:
        if isinstance(items, (str, bytes)):
            raise TypeError("items must be a collection of review items, not text")
        snapshot = tuple(items)
        if any(
            not isinstance(item, (DeviceCandidate, ConfirmedDevice, ExcludedDevice))
            for item in snapshot
        ):
            raise TypeError(
                "items must contain DeviceCandidate, ConfirmedDevice, or ExcludedDevice"
            )
        return list(snapshot)

    def _item(self, row: int) -> ReviewItem:
        if not 0 <= row < len(self._items):
            raise IndexError(f"Review row out of range: {row}")
        return self._items[row]

    def set_items(self, items: Iterable[ReviewItem]) -> None:
        """Replace all rows with a validated snapshot and reset the view."""
        snapshot = self._validated_items(items)
        self.beginResetModel()
        self._items = snapshot
        self.endResetModel()
        self.statsChanged.emit()

    def get_item(self, row: int) -> ReviewItem:
        return self._item(row)

    def candidate_for(self, row: int) -> DeviceCandidate:
        """Return the immutable candidate snapshot behind any review status."""
        return _candidate(self._item(row))

    def counts_by_status(self) -> ReviewCounts:
        statuses = [_status(item) for item in self._items]
        missing = sum(
            1
            for item in self._items
            if _status(item) is ReviewStatus.PENDING
            and _candidate(item).details.missing_fields
        )
        return ReviewCounts(
            total=len(self._items),
            pending=statuses.count(ReviewStatus.PENDING),
            confirmed=statuses.count(ReviewStatus.CONFIRMED),
            excluded=statuses.count(ReviewStatus.EXCLUDED),
            missing_fields=missing,
        )

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._items)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(COLUMN_HEADERS)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> object:
        if (
            role == Qt.ItemDataRole.DisplayRole
            and orientation == Qt.Orientation.Horizontal
            and 0 <= section < len(COLUMN_HEADERS)
        ):
            return COLUMN_HEADERS[section]
        return super().headerData(section, orientation, role)

    def data(
        self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole
    ) -> object:
        if not index.isValid():
            return None
        item = self._item(index.row())
        candidate = _candidate(item)
        column = index.column()

        if role == Qt.ItemDataRole.TextAlignmentRole and column == QUANTITY_COLUMN:
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        if role not in (
            Qt.ItemDataRole.DisplayRole,
            Qt.ItemDataRole.EditRole,
        ):
            return None
        if column == TAG_COLUMN:
            return _tag(candidate.source)
        if column == 1:
            return candidate.source.handle
        if column == 2:
            return candidate.details.name
        if column == 3:
            return candidate.details.product_code
        if column == 4:
            return candidate.details.specification
        if column == 5:
            return candidate.details.unit
        if column == QUANTITY_COLUMN:
            return (
                _format_quantity(candidate.details.quantity)
                if candidate.details.quantity is not None
                else ""
            )
        if column == STATUS_COLUMN:
            return _status(item).value.upper()
        if column == ROLE_COLUMN:
            return candidate.source_role.value.upper()
        return None

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        flags = Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled
        if (
            _status(self._item(index.row())) is ReviewStatus.PENDING
            and index.column() in EDITABLE_COLUMNS
        ):
            flags |= Qt.ItemFlag.ItemIsEditable
        return flags

    def setData(
        self,
        index: QModelIndex,
        value: object,
        role: int = Qt.ItemDataRole.EditRole,
    ) -> bool:
        if not index.isValid() or role != Qt.ItemDataRole.EditRole:
            return False
        item = self._item(index.row())
        if _status(item) is not ReviewStatus.PENDING:
            self.operationRejected.emit(
                "Chỉ mục đang chờ rà soát (PENDING) mới được sửa thông tin."
            )
            return False

        candidate = _candidate(item)
        column = index.column()
        try:
            if column in _TEXT_FIELDS:
                text = "" if value is None else str(value).strip()
                details = replace(candidate.details, **{_TEXT_FIELDS[column]: text})
            elif column == QUANTITY_COLUMN:
                details = replace(candidate.details, quantity=_parse_quantity(value))
            else:
                return False
            self.revise_item(index.row(), details)
        except (TypeError, ValueError) as error:
            self.operationRejected.emit(str(error))
            return False
        return True

    def _replace_item(self, row: int, item: ReviewItem) -> None:
        self._items[row] = item
        self.dataChanged.emit(
            self.index(row, 0), self.index(row, len(COLUMN_HEADERS) - 1)
        )
        self.statsChanged.emit()

    def revise_item(self, row: int, new_details: DeviceDetails) -> DeviceCandidate:
        """Update details and always create a new pending snapshot."""
        if not isinstance(new_details, DeviceDetails):
            raise TypeError("new_details must be a DeviceDetails")
        revised = self._item(row).revise(new_details)
        self._replace_item(row, revised)
        return revised

    def confirm_item(
        self, row: int, reviewed_by: str, quantity_evidence: str
    ) -> ConfirmedDevice:
        item = self._item(row)
        if _status(item) is not ReviewStatus.PENDING:
            raise ValueError(
                "Chỉ mục đang chờ rà soát (PENDING) mới có thể xác nhận."
            )
        candidate = _candidate(item)
        if candidate.source_role is SourceRole.COMPARISON:
            raise ValueError(
                "Không thể xác nhận: nguồn đối chiếu (COMPARISON) "
                "không tạo đóng góp xác nhận cho BOM."
            )
        reviewer = _required_text(reviewed_by, "Người rà soát")
        evidence = _required_text(quantity_evidence, "Căn cứ số lượng")
        missing = candidate.details.missing_fields
        if missing:
            labels = ", ".join(_FIELD_LABELS.get(field, field) for field in missing)
            raise ValueError(f"Không thể xác nhận: thiếu trường bắt buộc: {labels}.")
        confirmed = candidate.confirm(
            reviewed_by=reviewer, quantity_evidence=evidence
        )
        self._replace_item(row, confirmed)
        return confirmed

    def exclude_item(self, row: int, reviewed_by: str, reason: str) -> ExcludedDevice:
        reviewer = _required_text(reviewed_by, "Người rà soát")
        exclusion_reason = _required_text(reason, "Lý do loại trừ")
        excluded = _candidate(self._item(row)).exclude(
            reviewed_by=reviewer, reason=exclusion_reason
        )
        self._replace_item(row, excluded)
        return excluded

    def reset_item(self, row: int) -> DeviceCandidate:
        """Return confirmed/excluded/pending items to an editable pending snapshot."""
        candidate = _candidate(self._item(row))
        return self.revise_item(row, candidate.details)


__all__ = [
    "COLUMN_HEADERS",
    "EDITABLE_COLUMNS",
    "ReviewCounts",
    "ReviewItem",
    "ReviewTableModel",
]
