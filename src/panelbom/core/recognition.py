"""Nhận dạng văn bản và khối CAD cho bản vẽ tủ điện, độc lập với Qt/PySide6.

Module này chỉ giải mã, phân loại và gợi ý; mọi quyết định xác nhận hay chốt BOM
được giữ ở lớp gọi sau khi người dùng xem xét.
"""

from __future__ import annotations

import functools
import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import StrEnum

from ezdxf.tools.text import plain_mtext

from panelbom.core.models import DeviceDetails

_DEFAULT_QUANTITY = Decimal("1")
_UNICODE_ESCAPE = re.compile(r"\\U\+([0-9A-Fa-f]{4})")
_MULTISPACE = re.compile(r"[ \t\f\v\r]+")
_MULTILINE = re.compile(r"\n+")


class CadTextCategory(StrEnum):
    """Nhóm văn bản CAD sau khi phân loại."""

    DESCRIPTION = "description"
    SYMBOL_TAG = "symbol_tag"
    DEVICE_INFO = "device_info"
    UNCLASSIFIED = "unclassified"


class CadBlockCategory(StrEnum):
    """Nhóm khối INSERT không có ATTRIB chuẩn sau khi phân loại."""

    DEVICE_BLOCK = "device_block"
    GRAPHICAL_OR_TITLE = "graphical_or_title"
    ANONYMOUS_BLOCK = "anonymous_block"
    UNCLASSIFIED = "unclassified"


@dataclass(frozen=True)
class BlockNameRule:
    """Quy tắc khớp tên block hình học để gợi ý thiết bị."""

    rule_id: str
    pattern: str
    name: str = ""
    product_code: str = ""
    specification: str = ""
    unit: str = "cái"
    quantity: Decimal | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.rule_id, str) or not self.rule_id.strip():
            raise ValueError("rule_id must be nonblank text")
        try:
            re.compile(self.pattern)
        except re.error as error:
            raise ValueError(
                f"BlockNameRule {self.rule_id!r} has invalid pattern: {error}"
            ) from error
        if self.quantity is not None and (
            not self.quantity.is_finite() or self.quantity <= 0
        ):
            raise ValueError("quantity must be finite and greater than zero")


@dataclass(frozen=True)
class TextDeviceRule:
    """Quy tắc regex nhận diện thông tin thiết bị trong văn bản CAD."""

    rule_id: str
    pattern: str
    name: str = ""
    product_code: str = ""
    specification: str = ""
    unit: str = "cái"
    quantity: Decimal | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.rule_id, str) or not self.rule_id.strip():
            raise ValueError("rule_id must be nonblank text")
        try:
            re.compile(self.pattern)
        except re.error as error:
            raise ValueError(
                f"TextDeviceRule {self.rule_id!r} has invalid pattern: {error}"
            ) from error
        if self.quantity is not None and (
            not self.quantity.is_finite() or self.quantity <= 0
        ):
            raise ValueError("quantity must be finite and greater than zero")


@dataclass(frozen=True)
class RecognitionProfile:
    """Hồ sơ quy tắc nhận dạng cho một kiểu bản vẽ tủ điện."""

    name: str
    version: str = "1.0"
    block_rules: tuple[BlockNameRule, ...] = ()
    text_device_rules: tuple[TextDeviceRule, ...] = ()
    ignored_block_names: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("name must be nonblank text")
        if not isinstance(self.version, str) or not self.version.strip():
            raise ValueError("version must be nonblank text")
        block_ids = [rule.rule_id for rule in self.block_rules]
        if len(block_ids) != len(set(block_ids)):
            raise ValueError("duplicate block rule_id in RecognitionProfile")
        text_ids = [rule.rule_id for rule in self.text_device_rules]
        if len(text_ids) != len(set(text_ids)):
            raise ValueError("duplicate text device rule_id in RecognitionProfile")


@dataclass(frozen=True)
class TextClassification:
    """Kết quả phân loại một chuỗi văn bản CAD."""

    raw_text: str
    decoded_text: str
    category: CadTextCategory
    matched_rule_id: str
    proposed_details: DeviceDetails | None
    reason: str

    def __post_init__(self) -> None:
        if not isinstance(self.raw_text, str):
            raise TypeError("raw_text must be text")
        if not isinstance(self.decoded_text, str):
            raise TypeError("decoded_text must be text")
        if not isinstance(self.category, CadTextCategory):
            raise TypeError("category must be a CadTextCategory")
        if not isinstance(self.matched_rule_id, str):
            raise TypeError("matched_rule_id must be text")
        if self.proposed_details is not None and not isinstance(
            self.proposed_details, DeviceDetails
        ):
            raise TypeError("proposed_details must be DeviceDetails or None")
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("reason must be nonblank text")


@dataclass(frozen=True)
class BlockClassification:
    """Kết quả phân loại một khối INSERT không có ATTRIB chuẩn."""

    block_name: str
    category: CadBlockCategory
    matched_rule_id: str
    proposed_details: DeviceDetails | None
    reason: str

    def __post_init__(self) -> None:
        if not isinstance(self.block_name, str):
            raise TypeError("block_name must be text")
        if not isinstance(self.category, CadBlockCategory):
            raise TypeError("category must be a CadBlockCategory")
        if not isinstance(self.matched_rule_id, str):
            raise TypeError("matched_rule_id must be text")
        if self.proposed_details is not None and not isinstance(
            self.proposed_details, DeviceDetails
        ):
            raise TypeError("proposed_details must be DeviceDetails or None")
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("reason must be nonblank text")


@functools.lru_cache(maxsize=None)
def _compile(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern)


def _strip_diacritics(value: str) -> str:
    """Loại bỏ dấu thanh để 'ĐÈN PHA ĐỎ' khớp 'DENPHADO' theo tên block không dấu."""
    replaced = value.replace("Đ", "D").replace("đ", "d")
    decomposed = unicodedata.normalize("NFKD", replaced)
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _normalize_block_name(name: str) -> str:
    cleaned = _strip_diacritics(name.strip().upper())
    return re.sub(r"[\s\-_.]+", "", cleaned)


def _single_line(text: str) -> str:
    return " ".join(text.split())


def decode_cad_text(raw_text: str) -> str:
    """Giải mã chuỗi định dạng CAD (TEXT/MTEXT) về văn bản sạch.

    Hàm này chỉ trả về chuỗi mới, tuyệt đối không sửa chuỗi ``raw_text`` gốc
    được lưu trên ``SourceReference``.
    """
    if not isinstance(raw_text, str):
        raise TypeError("raw_text must be text")
    text = plain_mtext(raw_text)
    text = _UNICODE_ESCAPE.sub(
        lambda match: chr(int(match.group(1), 16)), text
    )
    text = unicodedata.normalize("NFC", text)
    text = _MULTISPACE.sub(" ", text)
    text = _MULTILINE.sub("\n", text)
    return text.strip()


_DESCRIPTION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"^MẶT (BÊN|CÁNH NGOÀI|CẠNH NGOÀI|CÁNH TRONG|TRONG TỦ|NGOÀI TỦ|BỐ TRÍ THIẾT BỊ|ĐÁY\b)",
            re.IGNORECASE,
        ),
        "description-face-heading",
    ),
    (
        re.compile(r"\bSƠ ĐỒ NGUYÊN LÝ\b", re.IGNORECASE),
        "description-single-line-diagram",
    ),
    (
        re.compile(r"^TỦ (MẪU|TỔNG|TỤ BÙ|ĐIỆN|PHÂN PHỐI)\b", re.IGNORECASE),
        "description-cabinet-title",
    ),
    (
        re.compile(r"^CHI TIẾT TỦ\b", re.IGNORECASE),
        "description-cabinet-detail-title",
    ),
    (
        re.compile(r"^GHI CHÚ\s*:", re.IGNORECASE),
        "description-admin-note",
    ),
    (
        re.compile(r"^HOTLINE\s*:", re.IGNORECASE),
        "description-admin-note",
    ),
    (
        re.compile(r"^SL\s*:", re.IGNORECASE),
        "description-quantity-note",
    ),
    (
        re.compile(r"^SỐ LƯỢNG\s*:", re.IGNORECASE),
        "description-quantity-note",
    ),
    (
        re.compile(r"^TỈ LỆ\s*:", re.IGNORECASE),
        "description-scale-note",
    ),
)

_SYMBOL_TAG_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"^(kWh|kVAr|kVA|kA|kW|Hz|LOGO)$", re.IGNORECASE),
        "symbol-unit-label",
    ),
    (
        re.compile(r"^(PE|PEN|GND|N)$", re.IGNORECASE),
        "symbol-device-tag",
    ),
    (
        # Yêu cầu ít nhất 1 chữ số để từ viết tắt thiết bị (như MCB, ABC)
        # không bị gán nhầm là SYMBOL_TAG.
        re.compile(r"^[A-Z]{1,3}[-.]?[0-9]{1,3}$", re.IGNORECASE),
        "symbol-device-tag",
    ),
)


def _device_details_from_match(
    rule: TextDeviceRule, match: re.Match[str]
) -> DeviceDetails:
    def _group(name: str) -> str:
        try:
            value = match.group(name)
        except IndexError:
            return ""
        return value if value is not None else ""

    quantity = rule.quantity
    quantity_text = _group("quantity")
    if quantity_text:
        try:
            parsed = Decimal(quantity_text)
        except InvalidOperation:
            parsed = None
        if (
            parsed is not None
            and parsed.is_finite()
            and parsed > 0
        ):
            quantity = parsed
    if quantity is None:
        quantity = _DEFAULT_QUANTITY
    return DeviceDetails(
        name=_group("name") or rule.name,
        product_code=_group("product_code") or rule.product_code,
        specification=_group("specification") or rule.specification,
        unit=_group("unit") or rule.unit,
        quantity=quantity,
    )


def classify_text(
    raw_text: str, profile: RecognitionProfile | None = None
) -> TextClassification:
    """Phân loại văn bản CAD theo thứ tự ưu tiên chặt chẽ.

    1. DESCRIPTION: tiêu đề mặt tủ/hình chiếu, tiêu đề tủ, ghi chú hành chính.
    2. SYMBOL_TAG: ký hiệu rời, đơn vị, nhãn ngắn.
    3. DEVICE_INFO: chỉ khi khớp rõ ràng TextDeviceRule trong profile.
    4. UNCLASSIFIED: phần còn lại.
    """
    if not isinstance(raw_text, str):
        raise TypeError("raw_text must be text")
    decoded = decode_cad_text(raw_text)
    search_text = _single_line(decoded)

    # 1. DESCRIPTION được kiểm tra trước để tiêu đề chứa từ khóa thiết bị
    #    (ví dụ "TỦ MẪU A - MCCB...") không bao giờ bị nhận nhầm thành thiết bị.
    for pattern, rule_id in _DESCRIPTION_PATTERNS:
        if pattern.search(search_text):
            return TextClassification(
                raw_text=raw_text,
                decoded_text=decoded,
                category=CadTextCategory.DESCRIPTION,
                matched_rule_id=rule_id,
                proposed_details=None,
                reason=(
                    "Văn bản mô tả/tiêu đề ("
                    + rule_id
                    + "), không tạo ứng viên thiết bị."
                ),
            )

    # 2. SYMBOL_TAG: ký hiệu thiết bị đơn lẻ hoặc ký hiệu đơn vị/nhãn rời.
    for pattern, rule_id in _SYMBOL_TAG_PATTERNS:
        if pattern.fullmatch(search_text):
            return TextClassification(
                raw_text=raw_text,
                decoded_text=decoded,
                category=CadTextCategory.SYMBOL_TAG,
                matched_rule_id=rule_id,
                proposed_details=None,
                reason=(
                    "Ký hiệu rời/đơn vị ("
                    + rule_id
                    + "), dùng để đối chiếu chứ không tự tạo dòng BOM."
                ),
            )

    # 3. DEVICE_INFO chỉ đối chiếu quy tắc rõ ràng trong profile.
    if profile is not None:
        for rule in profile.text_device_rules:
            match = _compile(rule.pattern).search(search_text)
            if match is not None:
                details = _device_details_from_match(rule, match)
                return TextClassification(
                    raw_text=raw_text,
                    decoded_text=decoded,
                    category=CadTextCategory.DEVICE_INFO,
                    matched_rule_id=rule.rule_id,
                    proposed_details=details,
                    reason=(
                        "Khớp quy tắc thiết bị '"
                        + rule.rule_id
                        + "', tạo ứng viên chờ duyệt."
                    ),
                )

    # 4. UNCLASSIFIED: không khớp quy tắc nào.
    return TextClassification(
        raw_text=raw_text,
        decoded_text=decoded,
        category=CadTextCategory.UNCLASSIFIED,
        matched_rule_id="",
        proposed_details=None,
        reason="Không khớp quy tắc mô tả, ký hiệu hoặc thiết bị nào trong hồ sơ.",
    )


def classify_block(
    block_name: str, profile: RecognitionProfile | None = None
) -> BlockClassification:
    """Phân loại khối INSERT không có bộ ATTRIB chuẩn dưới một RecognitionProfile.

    Block ẩn danh (*... hoặc A$C...) không bao giờ được suy diễn thành thiết bị.
    """
    if not isinstance(block_name, str):
        raise TypeError("block_name must be text")
    if profile is None:
        return BlockClassification(
            block_name=block_name,
            category=CadBlockCategory.UNCLASSIFIED,
            matched_rule_id="",
            proposed_details=None,
            reason="Không có hồ sơ nhận dạng; tên block không được suy diễn.",
        )

    # 1. Block ẩn danh CAD: không tự suy diễn thiết bị từ tên ẩn danh.
    cleaned_name = block_name.strip()
    if cleaned_name.startswith("*") or cleaned_name.upper().startswith("A$C"):
        return BlockClassification(
            block_name=block_name,
            category=CadBlockCategory.ANONYMOUS_BLOCK,
            matched_rule_id="",
            proposed_details=None,
            reason=(
                "Block ẩn danh CAD '"
                + block_name
                + "'; không suy diễn thiết bị từ tên ẩn danh."
            ),
        )

    # 2. Tên block nằm trong danh sách đồ họa/khung tên bị bỏ qua.
    normalized_upper = block_name.strip().upper()
    for ignored in profile.ignored_block_names:
        if normalized_upper == ignored.strip().upper():
            return BlockClassification(
                block_name=block_name,
                category=CadBlockCategory.GRAPHICAL_OR_TITLE,
                matched_rule_id="",
                proposed_details=None,
                reason=(
                    "Block '"
                    + block_name
                    + "' nằm trong danh sách đồ họa/khung tên bị bỏ qua ("
                    + ignored
                    + ")."
                ),
            )

    # 3. Khớp quy tắc tên block hình học → thiết bị chờ duyệt.
    normalized = _normalize_block_name(block_name)
    for rule in profile.block_rules:
        if _compile(rule.pattern).fullmatch(normalized):
            details = DeviceDetails(
                name=rule.name,
                product_code=rule.product_code,
                specification=rule.specification,
                unit=rule.unit,
                quantity=rule.quantity
                if rule.quantity is not None
                else _DEFAULT_QUANTITY,
            )
            return BlockClassification(
                block_name=block_name,
                category=CadBlockCategory.DEVICE_BLOCK,
                matched_rule_id=rule.rule_id,
                proposed_details=details,
                reason=(
                    "Block '"
                    + block_name
                    + "' khớp quy tắc thiết bị '"
                    + rule.rule_id
                    + "', tạo ứng viên chờ duyệt."
                ),
            )

    # 4. Tên block lạ hoặc vô nghĩa.
    return BlockClassification(
        block_name=block_name,
        category=CadBlockCategory.UNCLASSIFIED,
        matched_rule_id="",
        proposed_details=None,
        reason=(
            "Tên block '"
            + block_name
            + "' không khớp quy tắc nào trong hồ sơ nhận dạng."
        ),
    )


def default_industrial_panel_profile() -> RecognitionProfile:
    """Hồ sơ mẫu cho tủ điện công nghiệp (dữ liệu tổng hợp, không phải hồ sơ công ty)."""

    return RecognitionProfile(
        name="industrial-panel-v1",
        version="1.0",
        ignored_block_names=("KHUNG_TEN", "TITLE_BLOCK", "LOGO"),
        block_rules=(
            BlockNameRule(
                "blk-den-pha-do", "DENPHADO",
                name="Đèn báo pha đỏ",
                product_code="DEMO-LIGHT-RED",
                specification="Ø22 220V",
                unit="cái",
            ),
            BlockNameRule(
                "blk-den-pha-vang", "DENPHAVANG",
                name="Đèn báo pha vàng",
                product_code="DEMO-LIGHT-YELLOW",
                specification="Ø22 220V",
                unit="cái",
            ),
            BlockNameRule(
                "blk-den-pha-xanh", "DENPHAXANH",
                name="Đèn báo pha xanh",
                product_code="DEMO-LIGHT-GREEN",
                specification="Ø22 220V",
                unit="cái",
            ),
            BlockNameRule(
                "blk-den-pha-any", "DENPHA.*",
                name="Đèn báo pha",
                product_code="DEMO-LIGHT",
                specification="Ø22 220V",
                unit="cái",
            ),
            BlockNameRule(
                "blk-fuse-front-taiwan", "FUSEFRONTTAIWAN",
                name="Đế cầu chì",
                product_code="DEMO-FUSE-TW",
                specification="H-type front",
                unit="cái",
            ),
            BlockNameRule(
                "blk-fuse-base", "FUSEBASE.*",
                name="Đế cầu chì",
                product_code="DEMO-FUSE",
                specification="front-type",
                unit="cái",
            ),
            BlockNameRule(
                "blk-ms722", "MS722",
                name="Khóa tủ MS722",
                product_code="DEMO-MS722",
                specification="cam lock",
                unit="cái",
            ),
            BlockNameRule(
                "blk-khoa-treo", "KHOATREO",
                name="Khóa treo tủ",
                product_code="DEMO-LOCK-HOOK",
                specification="hook type",
                unit="cái",
            ),
            BlockNameRule(
                "blk-hand-1-1", "HAND11",
                name="Tay nắm tủ",
                product_code="DEMO-HANDLE-1",
                specification="type 1-1",
                unit="cái",
            ),
            BlockNameRule(
                "blk-hand-1-2", "HAND12",
                name="Tay nắm tủ",
                product_code="DEMO-HANDLE-2",
                specification="type 1-2",
                unit="cái",
            ),
            BlockNameRule(
                "blk-ban-le-hl012b", "BANLEHL012B",
                name="Bản lề HL 012 B",
                product_code="DEMO-HINGE-012",
                specification="HL 012 B",
                unit="cái",
            ),
            BlockNameRule(
                "blk-ban-le-hl011d", "HL011D",
                name="Bản lề HL011-D",
                product_code="DEMO-HINGE-011",
                specification="HL011-D",
                unit="cái",
            ),
            BlockNameRule(
                "blk-phip-kep-4phase-side", "PHIPKEP4PHASESIDE",
                name="Kẹp phíp thanh cái 4 pha",
                product_code="DEMO-TERM-4P",
                specification="4-phase side",
                unit="cái",
            ),
        ),
        text_device_rules=(
            TextDeviceRule(
                "dev-mccb",
                r"MCCB\s+(?P<specification>\d+P\s+\d+A)",
                name="MCCB",
                product_code="DEMO-MCCB",
                unit="cái",
                quantity=Decimal("1"),
            ),
            TextDeviceRule(
                "dev-mcb",
                r"MCB\s+(?P<specification>\d+P\s+\d+A)",
                name="MCB",
                product_code="DEMO-MCB",
                unit="cái",
                quantity=Decimal("1"),
            ),
            TextDeviceRule(
                "dev-abn-series",
                r"ABN/ABS/ABH250c",
                name="ABN/ABS/ABH250c",
                product_code="DEMO-ABN250",
                specification="molded-case series",
                unit="cái",
                quantity=Decimal("1"),
            ),
            TextDeviceRule(
                "dev-contactor",
                r"Contactor\s+(?P<specification>\d+P\s+\d+A\s+\d+V)",
                name="Contactor",
                product_code="DEMO-CONTACTOR",
                unit="cái",
                quantity=Decimal("1"),
            ),
            TextDeviceRule(
                "dev-starter",
                r"Khởi động từ\s+(?P<specification>\d+kW)",
                name="Khởi động từ",
                product_code="DEMO-STARTER",
                unit="cái",
                quantity=Decimal("1"),
            ),
            TextDeviceRule(
                "dev-indicator-light",
                r"Đèn báo pha\s+(?P<specification>Ø\s*\d+\s+\d+V)",
                name="Đèn báo pha",
                product_code="DEMO-INDICATOR",
                unit="cái",
                quantity=Decimal("1"),
            ),
            TextDeviceRule(
                "dev-m8-lug",
                r"Bulon M8 tiếp địa tủ",
                name="Bulon M8 tiếp địa tủ",
                product_code="DEMO-LUG-M8",
                specification="panel earth lug",
                unit="cái",
                quantity=Decimal("1"),
            ),
        ),
    )


__all__ = [
    "BlockNameRule",
    "BlockClassification",
    "CadBlockCategory",
    "CadTextCategory",
    "default_industrial_panel_profile",
    "decode_cad_text",
    "classify_block",
    "classify_text",
    "RecognitionProfile",
    "TextClassification",
    "TextDeviceRule",
]
