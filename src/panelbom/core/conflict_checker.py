"""Kiểm tra xung đột dữ liệu BOM và chặn xác nhận khi còn mâu thuẫn.

Toàn bộ module độc lập với Qt/PySide6. Tái sử dụng ``normalize_unit`` từ
``catalog_io`` thay vì sao chép lại bảng quy đổi đơn vị.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from panelbom.core.bom_builder import BomBuildResult, ReviewItem, build_bom
from panelbom.core.catalog_io import Catalog, normalize_unit
from panelbom.core.models import (
    CadEntityType,
    ConfirmedDevice,
    DeviceCandidate,
    DeviceDetails,
    ExcludedDevice,
    SourceReference,
    SourceRole,
)


class ConflictKind(StrEnum):
    """Loại mâu thuẫn / nguy cơ đếm trùng phát hiện khi rà soát."""

    DUPLICATE_SOURCE = "duplicate_source"
    OVERLAP_DUPLICATE = "overlap_duplicate"
    DUPLICATE_TAG = "duplicate_tag"
    PRODUCT_CODE_CONFLICT = "product_code_conflict"
    CATALOG_MISMATCH = "catalog_mismatch"
    COMPARISON_MISMATCH = "comparison_mismatch"
    UNQUANTIFIED_COMPARISON = "unquantified_comparison"


class ConflictSeverity(StrEnum):
    """Mức độ ảnh hưởng của một phát hiện mâu thuẫn."""

    BLOCKER = "blocker"
    WARNING = "warning"


class ReconciliationStatus(StrEnum):
    """Trạng thái đối soát số lượng giữa nguồn PRIMARY và COMPARISON."""

    MATCH = "match"
    MISMATCH = "mismatch"
    MISSING_IN_PRIMARY = "missing_in_primary"
    PRIMARY_ONLY = "primary_only"


@dataclass(frozen=True)
class ConflictFinding:
    """Một phát hiện mâu thuẫn hoặc nguy cơ đếm trùng."""

    kind: ConflictKind
    severity: ConflictSeverity
    panel_id: str
    message: str
    candidate_ids: tuple[str, ...]
    handles: tuple[str, ...]
    product_code: str = ""
    tag: str = ""


@dataclass(frozen=True)
class ComparisonReconciliationRow:
    """Một dòng đối soát số lượng theo (panel_id, product_code).

    ``primary_confirmed_qty`` là số lượng thực tế vào BOM; nguồn COMPARISON
    không bao giờ được cộng vào, do đó bom_qty luôn bằng ``primary_confirmed_qty``.
    """

    panel_id: str
    product_code: str
    primary_confirmed_qty: Decimal
    primary_pending_qty: Decimal
    comparison_qty: Decimal
    status: ReconciliationStatus


@dataclass(frozen=True)
class ConflictReport:
    """Báo cáo tổng hợp tất cả phát hiện và khả năng chốt BOM."""

    findings: tuple[ConflictFinding, ...]
    reconciliations: tuple[ComparisonReconciliationRow, ...]
    pending_count: int
    confirmed_count: int
    excluded_count: int

    @property
    def blockers(self) -> tuple[ConflictFinding, ...]:
        return tuple(f for f in self.findings if f.severity is ConflictSeverity.BLOCKER)

    @property
    def warnings(self) -> tuple[ConflictFinding, ...]:
        return tuple(f for f in self.findings if f.severity is ConflictSeverity.WARNING)

    @property
    def blocker_count(self) -> int:
        return len(self.blockers)

    @property
    def warning_count(self) -> int:
        return len(self.warnings)

    @property
    def has_blockers(self) -> bool:
        return self.blocker_count > 0

    @property
    def can_finalize(self) -> bool:
        return self.pending_count == 0 and not self.has_blockers

    def require_can_finalize(self) -> None:
        """Ném :class:`ConflictBlockingError` nếu BOM chưa đủ điều kiện chốt."""
        if not self.can_finalize:
            parts: list[str] = []
            if self.pending_count > 0:
                parts.append(f"còn {self.pending_count} mục chưa xác nhận")
            parts.extend(finding.message for finding in self.blockers)
            raise ConflictBlockingError(
                "Không thể xác nhận BOM: " + "; ".join(parts), report=self
            )


class ConflictBlockingError(ValueError):
    """Lỗi chặn xác nhận/xuất BOM, kèm theo báo cáo mâu thuẫn chi tiết."""

    def __init__(self, message: str, report: ConflictReport | None = None) -> None:
        super().__init__(message)
        self.report = report


def _norm_text(value: str) -> str:
    """Chuẩn hóa văn bản: NFC, không phân biệt hoa thường, gom khoảng trắng."""
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


def _norm_spec(value: str) -> str:
    """Chuẩn hóa thông số kỹ thuật, bỏ khác biệt dấu phẩy hoặc chấm phẩy."""
    normalized = unicodedata.normalize("NFC", value).casefold()
    return " ".join(re.sub(r"[,;/]+", " ", normalized).split())


def _source_role_of(item: ReviewItem) -> SourceRole:
    if isinstance(item, DeviceCandidate):
        return item.source_role
    if isinstance(item, ConfirmedDevice):
        return item.candidate.source_role
    if isinstance(item, ExcludedDevice):
        return item.candidate.source_role
    raise TypeError(f"Không hỗ trợ loại mục kiểm soát: {type(item)!r}")


def _source_of(item: ReviewItem) -> SourceReference:
    if isinstance(item, DeviceCandidate):
        return item.source
    if isinstance(item, (ConfirmedDevice, ExcludedDevice)):
        return item.candidate.source
    raise TypeError(f"Không hỗ trợ loại mục kiểm soát: {type(item)!r}")


def _panel_id_of(item: ReviewItem) -> str:
    if isinstance(item, DeviceCandidate):
        return item.panel_id
    if isinstance(item, (ConfirmedDevice, ExcludedDevice)):
        return item.candidate.panel_id
    raise TypeError(f"Không hỗ trợ loại mục kiểm soát: {type(item)!r}")


def _details_of(item: ReviewItem) -> DeviceDetails:
    if isinstance(item, DeviceCandidate):
        return item.details
    if isinstance(item, (ConfirmedDevice, ExcludedDevice)):
        return item.candidate.details
    raise TypeError(f"Không hỗ trợ loại mục kiểm soát: {type(item)!r}")


def _candidate_id_of(item: ReviewItem) -> str:
    if isinstance(item, DeviceCandidate):
        return item.candidate_id
    if isinstance(item, (ConfirmedDevice, ExcludedDevice)):
        return item.candidate.candidate_id
    raise TypeError(f"Không hỗ trợ loại mục kiểm soát: {type(item)!r}")


def _tag_of(item: ReviewItem) -> str:
    for attribute in _source_of(item).attributes:
        if attribute.tag.strip().upper() == "TAG":
            return attribute.text
    return ""


def _quantity_of(item: ReviewItem) -> Decimal | None:
    return _details_of(item).quantity


def _is_excluded(item: ReviewItem) -> bool:
    return isinstance(item, ExcludedDevice)


def _is_primary(item: ReviewItem) -> bool:
    return _source_role_of(item) is SourceRole.PRIMARY


def _is_comparison(item: ReviewItem) -> bool:
    return _source_role_of(item) is SourceRole.COMPARISON


def _validate_tolerance(position_tolerance: object) -> float:
    if isinstance(position_tolerance, bool) or not isinstance(
        position_tolerance, (int, float)
    ):
        raise TypeError("position_tolerance phải là số thực")
    if not math.isfinite(position_tolerance) or position_tolerance < 0:
        raise ValueError("position_tolerance phải hữu hạn và không âm")
    return float(position_tolerance)


def _distance_3d(
    a: tuple[float, float, float], b: tuple[float, float, float]
) -> float:
    return math.dist(a, b)


def _check_duplicate_source(
    items: tuple[ReviewItem, ...], findings: list[ConflictFinding]
) -> None:
    """Trùng source_key (bản vẽ, đường chèn, handle) giữa >= 2 mục chưa loại trừ."""
    groups: dict[tuple, list[ReviewItem]] = defaultdict(list)
    for item in items:
        groups[_source_of(item).source_key].append(item)
    for source_key, group in groups.items():
        if len(group) < 2:
            continue
        drawing_sha, insertion_path, handle = source_key
        findings.append(
            ConflictFinding(
                kind=ConflictKind.DUPLICATE_SOURCE,
                severity=ConflictSeverity.BLOCKER,
                panel_id=_panel_id_of(group[0]),
                message=(
                    f"Trùng nguồn CAD {handle!r} (bản vẽ {drawing_sha[:12]}..., "
                    f"đường chèn {insertion_path}) xuất hiện ở {len(group)} mục"
                ),
                candidate_ids=tuple(sorted(_candidate_id_of(i) for i in group)),
                handles=tuple(sorted(_source_of(i).handle for i in group)),
            )
        )


def _check_overlap_duplicate(
    items: tuple[ReviewItem, ...],
    tolerance: float,
    findings: list[ConflictFinding],
) -> None:
    """Khác source_key nhưng chèn chồng khít cùng vị trí và đặc điểm CAD."""
    groups: dict[tuple, list[ReviewItem]] = defaultdict(list)
    for item in items:
        source = _source_of(item)
        if source.entity_type is CadEntityType.INSERT:
            block_key = ("BLOCK", source.block_name or "")
        else:
            block_key = ("TEXT", source.raw_text)
        group_key = (
            source.drawing.sha256,
            _panel_id_of(item),
            _source_role_of(item),
            source.entity_type,
            source.layer,
            block_key,
        )
        groups[group_key].append(item)
    for group in groups.values():
        if len(group) < 2:
            continue
        for index_a in range(len(group)):
            for index_b in range(index_a + 1, len(group)):
                item_a, item_b = group[index_a], group[index_b]
                if _source_of(item_a).source_key == _source_of(item_b).source_key:
                    continue
                distance = _distance_3d(
                    _source_of(item_a).position, _source_of(item_b).position
                )
                if distance <= tolerance:
                    findings.append(
                        ConflictFinding(
                            kind=ConflictKind.OVERLAP_DUPLICATE,
                            severity=ConflictSeverity.BLOCKER,
                            panel_id=_panel_id_of(item_a),
                            message=(
                                f"Hai đối tượng CAD chèn chồng khít tại khoảng cách "
                                f"{distance:.6f} (ngưỡng {tolerance:g}) nhưng khác nguồn"
                            ),
                            candidate_ids=tuple(
                                sorted(
                                    (
                                        _candidate_id_of(item_a),
                                        _candidate_id_of(item_b),
                                    )
                                )
                            ),
                            handles=tuple(
                                sorted(
                                    (
                                        _source_of(item_a).handle,
                                        _source_of(item_b).handle,
                                    )
                                )
                            ),
                        )
                    )


def _check_duplicate_tag(
    items: tuple[ReviewItem, ...], findings: list[ConflictFinding]
) -> None:
    """Trùng TAG không rỗng trong cùng tủ, chỉ giữa các mục PRIMARY."""
    groups: dict[tuple[str, str], list[ReviewItem]] = defaultdict(list)
    for item in items:
        if not _is_primary(item):
            continue
        tag = _tag_of(item).strip()
        if not tag:
            continue
        groups[(_panel_id_of(item), _norm_text(tag))].append(item)
    for (panel_id, _), group in groups.items():
        if len(group) < 2:
            continue
        tag_value = _tag_of(group[0])
        findings.append(
            ConflictFinding(
                kind=ConflictKind.DUPLICATE_TAG,
                severity=ConflictSeverity.BLOCKER,
                panel_id=panel_id,
                message=f"Trùng TAG {tag_value!r} trong tủ {panel_id}",
                candidate_ids=tuple(sorted(_candidate_id_of(i) for i in group)),
                handles=tuple(sorted(_source_of(i).handle for i in group)),
                tag=tag_value,
            )
        )


def _check_product_code_conflict(
    items: tuple[ReviewItem, ...], findings: list[ConflictFinding]
) -> None:
    """Cùng mã hàng trong cùng tủ nhưng khác tên/thông số/đơn vị."""
    groups: dict[tuple[str, str], list[ReviewItem]] = defaultdict(list)
    for item in items:
        if not _is_primary(item):
            continue
        code = _details_of(item).product_code.strip()
        if not code:
            continue
        groups[(_panel_id_of(item), _norm_text(code))].append(item)
    for (panel_id, _), group in groups.items():
        if len(group) < 2:
            continue
        variants = {
            (
                _norm_text(_details_of(i).name),
                _norm_text(_details_of(i).specification),
                _norm_text(_details_of(i).unit),
            )
            for i in group
        }
        if len(variants) <= 1:
            continue
        code_value = _details_of(group[0]).product_code
        findings.append(
            ConflictFinding(
                kind=ConflictKind.PRODUCT_CODE_CONFLICT,
                severity=ConflictSeverity.BLOCKER,
                panel_id=panel_id,
                message=(
                    f"Mã hàng {code_value!r} trong tủ {panel_id} có "
                    f"{len(variants)} biến thể tên/thông số/đơn vị"
                ),
                candidate_ids=tuple(sorted(_candidate_id_of(i) for i in group)),
                handles=tuple(sorted(_source_of(i).handle for i in group)),
                product_code=code_value,
            )
        )


def _check_catalog_mismatch(
    items: tuple[ReviewItem, ...],
    catalog: Catalog | None,
    findings: list[ConflictFinding],
) -> None:
    """Đơn vị/thông số sai lệch so với Catalog khi mã hàng có trong danh mục."""
    if catalog is None:
        return
    for item in items:
        if not _is_primary(item):
            continue
        code = _details_of(item).product_code.strip()
        if not code:
            continue
        catalog_item = catalog.get(code)
        if catalog_item is None:
            continue
        details = _details_of(item)
        unit_norm = normalize_unit(details.unit)
        problems: list[str] = []
        if unit_norm != catalog_item.base_unit:
            problems.append(
                f"đơn vị {details.unit!r} chuẩn hóa thành {unit_norm!r} "
                f"khác catalog {catalog_item.base_unit!r}"
            )
        spec = details.specification.strip()
        catalog_spec = catalog_item.specification.strip()
        if spec and catalog_spec and _norm_spec(spec) != _norm_spec(catalog_spec):
            problems.append(f"thông số {spec!r} khác catalog {catalog_spec!r}")
        if problems:
            findings.append(
                ConflictFinding(
                    kind=ConflictKind.CATALOG_MISMATCH,
                    severity=ConflictSeverity.BLOCKER,
                    panel_id=_panel_id_of(item),
                    message="Mã hàng " + code + " không khớp catalog: " + "; ".join(problems),
                    candidate_ids=(_candidate_id_of(item),),
                    handles=(_source_of(item).handle,),
                    product_code=code,
                )
            )


def _reconcile_comparison(
    all_active: tuple[ReviewItem, ...],
    comparison_mismatch_blocks: bool,
    findings: list[ConflictFinding],
) -> tuple[ComparisonReconciliationRow, ...]:
    """Đối soát số lượng PRIMARY vs COMPARISON theo (panel_id, product_code)."""
    primary_confirmed: dict[tuple[str, str], Decimal] = defaultdict(
        lambda: Decimal("0")
    )
    primary_pending: dict[tuple[str, str], Decimal] = defaultdict(
        lambda: Decimal("0")
    )
    comparison_qty: dict[tuple[str, str], Decimal] = defaultdict(
        lambda: Decimal("0")
    )
    unquantified_keys: set[tuple[str, str]] = set()
    comparison_present: set[tuple[str, str]] = set()

    for item in all_active:
        code = _details_of(item).product_code.strip()
        panel_id = _panel_id_of(item)
        key = (panel_id, code)
        quantity = _quantity_of(item)

        if _is_primary(item):
            if not code or quantity is None:
                continue
            if isinstance(item, ConfirmedDevice):
                primary_confirmed[key] += quantity
            elif isinstance(item, DeviceCandidate):
                primary_pending[key] += quantity
        elif _is_comparison(item):
            if quantity is None:
                if code:
                    comparison_present.add(key)
                    unquantified_keys.add(key)
                findings.append(
                    ConflictFinding(
                        kind=ConflictKind.UNQUANTIFIED_COMPARISON,
                        severity=ConflictSeverity.WARNING,
                        panel_id=panel_id,
                        message=(
                            f"Mục đối chiếu {_candidate_id_of(item)} thiếu số lượng, "
                            "không thể đối soát"
                        ),
                        candidate_ids=(_candidate_id_of(item),),
                        handles=(_source_of(item).handle,),
                        product_code=code,
                    )
                )
            elif code:
                comparison_present.add(key)
                comparison_qty[key] += quantity

    rows: list[ComparisonReconciliationRow] = []
    all_keys = set(primary_confirmed) | set(primary_pending) | comparison_present
    for panel_id, product_code in sorted(all_keys):
        key = (panel_id, product_code)
        confirmed = primary_confirmed[key]
        pending = primary_pending[key]
        primary_total = confirmed + pending
        compared = comparison_qty[key]
        in_comparison = key in comparison_present
        has_quantity = key not in unquantified_keys

        if not in_comparison:
            if primary_total > 0:
                rows.append(
                    ComparisonReconciliationRow(
                        panel_id=panel_id,
                        product_code=product_code,
                        primary_confirmed_qty=confirmed,
                        primary_pending_qty=pending,
                        comparison_qty=Decimal("0"),
                        status=ReconciliationStatus.PRIMARY_ONLY,
                    )
                )
            continue

        if not has_quantity:
            # Đã ghi UNQUANTIFIED_COMPARISON ở trên. Coi comparison_qty = 0.
            rows.append(
                ComparisonReconciliationRow(
                    panel_id=panel_id,
                    product_code=product_code,
                    primary_confirmed_qty=confirmed,
                    primary_pending_qty=pending,
                    comparison_qty=Decimal("0"),
                    status=ReconciliationStatus.PRIMARY_ONLY
                    if primary_total > 0
                    else ReconciliationStatus.MATCH,
                )
            )
            continue

        mismatch_severity = (
            ConflictSeverity.BLOCKER
            if comparison_mismatch_blocks
            else ConflictSeverity.WARNING
        )
        if primary_total == 0:
            rows.append(
                ComparisonReconciliationRow(
                    panel_id=panel_id,
                    product_code=product_code,
                    primary_confirmed_qty=confirmed,
                    primary_pending_qty=pending,
                    comparison_qty=compared,
                    status=ReconciliationStatus.MISSING_IN_PRIMARY,
                )
            )
            findings.append(
                ConflictFinding(
                    kind=ConflictKind.COMPARISON_MISMATCH,
                    severity=mismatch_severity,
                    panel_id=panel_id,
                    message=(
                        f"Mã hàng {product_code!r} có trong đối chiếu tủ {panel_id} "
                        "nhưng thiếu ở nguồn chính"
                    ),
                    candidate_ids=(),
                    handles=(),
                    product_code=product_code,
                )
            )
        elif primary_total != compared:
            rows.append(
                ComparisonReconciliationRow(
                    panel_id=panel_id,
                    product_code=product_code,
                    primary_confirmed_qty=confirmed,
                    primary_pending_qty=pending,
                    comparison_qty=compared,
                    status=ReconciliationStatus.MISMATCH,
                )
            )
            findings.append(
                ConflictFinding(
                    kind=ConflictKind.COMPARISON_MISMATCH,
                    severity=mismatch_severity,
                    panel_id=panel_id,
                    message=(
                        f"Mã hàng {product_code!r} trong tủ {panel_id}: nguồn chính "
                        f"{primary_total} khác đối chiếu {compared}"
                    ),
                    candidate_ids=(),
                    handles=(),
                    product_code=product_code,
                )
            )
        else:
            rows.append(
                ComparisonReconciliationRow(
                    panel_id=panel_id,
                    product_code=product_code,
                    primary_confirmed_qty=confirmed,
                    primary_pending_qty=pending,
                    comparison_qty=compared,
                    status=ReconciliationStatus.MATCH,
                )
            )

    return tuple(rows)


def check_conflicts(
    items: Iterable[ReviewItem],
    *,
    comparison_items: Iterable[ReviewItem] = (),
    catalog: Catalog | None = None,
    panel_id: str | None = None,
    position_tolerance: float = 1e-3,
    comparison_mismatch_blocks: bool = True,
) -> ConflictReport:
    """Kiểm tra tất cả mâu thuẫn và trả về báo cáo bất biến.

    Mục đã loại trừ (``ExcludedDevice``) không tham gia phát hiện xung đột,
    trùng lặp hay đối soát.
    """
    if isinstance(items, (str, bytes)):
        raise TypeError("items phải là một tập hợp các mục kiểm soát, không phải văn bản")
    if isinstance(comparison_items, (str, bytes)):
        raise TypeError(
            "comparison_items phải là một tập hợp các mục kiểm soát, không phải văn bản"
        )
    items_snapshot = tuple(items)
    comparison_snapshot = tuple(comparison_items)

    for item in items_snapshot + comparison_snapshot:
        if not isinstance(
            item, (DeviceCandidate, ConfirmedDevice, ExcludedDevice)
        ):
            raise TypeError(
                "items phải chứa DeviceCandidate, ConfirmedDevice, hoặc ExcludedDevice"
            )

    position_tolerance = _validate_tolerance(position_tolerance)

    if panel_id is not None:
        if not isinstance(panel_id, str) or not panel_id.strip():
            raise ValueError("panel_id phải là văn bản không rỗng")
        items_snapshot = tuple(
            item for item in items_snapshot if _panel_id_of(item) == panel_id
        )
        comparison_snapshot = tuple(
            item for item in comparison_snapshot if _panel_id_of(item) == panel_id
        )

    if catalog is not None and not isinstance(catalog, Catalog):
        raise TypeError("catalog phải là Catalog hoặc None")
    if not isinstance(comparison_mismatch_blocks, bool):
        raise TypeError("comparison_mismatch_blocks phải là boolean")

    findings: list[ConflictFinding] = []

    # Chỉ mục chưa bị loại trừ tham gia phát hiện xung đột.
    active_items = tuple(item for item in items_snapshot if not _is_excluded(item))
    active_comparison = tuple(
        item for item in comparison_snapshot if not _is_excluded(item)
    )
    all_active = active_items + active_comparison

    pending_count = 0
    confirmed_count = 0
    excluded_count = 0
    for item in items_snapshot + comparison_snapshot:
        if _is_excluded(item):
            excluded_count += 1
        elif _is_primary(item):
            if isinstance(item, DeviceCandidate):
                pending_count += 1
            elif isinstance(item, ConfirmedDevice):
                confirmed_count += 1

    _check_duplicate_source(all_active, findings)
    _check_overlap_duplicate(all_active, position_tolerance, findings)
    _check_duplicate_tag(all_active, findings)
    _check_product_code_conflict(all_active, findings)
    _check_catalog_mismatch(all_active, catalog, findings)
    reconciliations = _reconcile_comparison(
        all_active, comparison_mismatch_blocks, findings
    )

    findings_tuple = tuple(
        sorted(
            findings,
            key=lambda finding: (
                finding.kind.value,
                finding.panel_id,
                finding.message,
                finding.candidate_ids,
                finding.handles,
            ),
        )
    )

    return ConflictReport(
        findings=findings_tuple,
        reconciliations=reconciliations,
        pending_count=pending_count,
        confirmed_count=confirmed_count,
        excluded_count=excluded_count,
    )


def build_verified_bom(
    items: Iterable[ReviewItem],
    *,
    comparison_items: Iterable[ReviewItem] = (),
    catalog: Catalog | None = None,
    panel_id: str | None = None,
    position_tolerance: float = 1e-3,
    comparison_mismatch_blocks: bool = True,
) -> BomBuildResult:
    """Lập BOM chỉ khi không còn mâu thuẫn chặn.

    Chạy :func:`check_conflicts`, gọi ``report.require_can_finalize()``, sau đó
    lọc bỏ các ``DeviceCandidate`` nguồn ``COMPARISON`` chỉ dùng để đối chiếu và
    gọi :func:`build_bom` để trả về kết quả sạch với ``is_final=True``.
    """
    if isinstance(items, (str, bytes)):
        raise TypeError("items phải là một tập hợp các mục kiểm soát, không phải văn bản")
    if isinstance(comparison_items, (str, bytes)):
        raise TypeError(
            "comparison_items phải là một tập hợp các mục kiểm soát, không phải văn bản"
        )
    items_snapshot = tuple(items)
    comparison_snapshot = tuple(comparison_items)

    report = check_conflicts(
        items_snapshot,
        comparison_items=comparison_snapshot,
        catalog=catalog,
        panel_id=panel_id,
        position_tolerance=position_tolerance,
        comparison_mismatch_blocks=comparison_mismatch_blocks,
    )
    report.require_can_finalize()

    verified_items = tuple(
        item
        for item in items_snapshot
        if isinstance(item, (ConfirmedDevice, ExcludedDevice))
        or (
            isinstance(item, DeviceCandidate)
            and item.source_role is SourceRole.PRIMARY
        )
    )
    return build_bom(verified_items, panel_id=panel_id)


__all__ = [
    "ConflictBlockingError",
    "ConflictFinding",
    "ConflictKind",
    "ConflictReport",
    "ConflictSeverity",
    "ComparisonReconciliationRow",
    "ReconciliationStatus",
    "build_verified_bom",
    "check_conflicts",
]
