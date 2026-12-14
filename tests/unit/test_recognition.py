"""Protect CAD text/block recognition rules: decoding, classification, immutability.

Toàn bộ kiểm thử này không khởi tạo Qt/PySide6.
"""

from dataclasses import FrozenInstanceError
from decimal import Decimal

import pytest

from panelbom.core.recognition import (
    BlockClassification,
    BlockNameRule,
    CadBlockCategory,
    CadTextCategory,
    RecognitionProfile,
    TextClassification,
    TextDeviceRule,
    classify_block,
    classify_text,
    decode_cad_text,
    default_industrial_panel_profile,
)


def test_decode_cad_text_strips_formatting_and_unicode_escape():
    assert decode_cad_text(r"T{\fArial|b0|i0|c0|p34;Ủ TỔNG 1000A - 5 LỘ RA}") == (
        "TỦ TỔNG 1000A - 5 LỘ RA"
    )
    assert decode_cad_text(r"{\fTimes New Roman|b0|i1|c0|p18;\LMẶT BÊN}") == "MẶT BÊN"
    assert decode_cad_text(r"\U+0110èn báo pha %%C22") == "Đèn báo pha Ø22"
    assert decode_cad_text("góc %%D và ký tự %%P") == "góc ° và ký tự ±"
    assert decode_cad_text("  nhiều   khoảng   ") == "nhiều khoảng"


def test_decode_cad_text_does_not_touch_original():
    raw = r"\U+0110èn báo pha %%C22"
    original = raw
    decoded = decode_cad_text(raw)
    assert raw == original
    assert decoded == "Đèn báo pha Ø22"
    assert decoded != raw


def test_decode_cad_text_rejects_non_text():
    with pytest.raises(TypeError):
        decode_cad_text(None)  # type: ignore[arg-type]


@pytest.fixture
def profile():
    return default_industrial_panel_profile()


@pytest.mark.parametrize(
    "raw_text, rule_id",
    [
        ("MẶT BÊN", "description-face-heading"),
        ("MẶT CÁNH NGOÀI", "description-face-heading"),
        ("MẶT BỐ TRÍ THIẾT BỊ", "description-face-heading"),
        ("SƠ ĐỒ NGUYÊN LÝ", "description-single-line-diagram"),
        ("GHI CHÚ: kiểm tra lại", "description-admin-note"),
        ("SL: 02 tủ", "description-quantity-note"),
        ("TỈ LỆ: 1:50", "description-scale-note"),
    ],
)
def test_classify_description_headings_and_notes(profile, raw_text, rule_id):
    result = classify_text(raw_text, profile)
    assert result.category is CadTextCategory.DESCRIPTION
    assert result.matched_rule_id == rule_id
    assert result.proposed_details is None
    assert result.raw_text == raw_text


def test_classify_title_containing_device_keyword_is_not_a_device(profile):
    # Phản ví dụ: tiêu đề chứa từ khóa thiết bị KHÔNG được nhận nhầm thành thiết bị.
    for raw_text in (
        "TỦ MẪU A - MCCB MCB công tơ",
        "CHI TIẾT TỦ TỤ BÙ 6x15KVAR",
        "TỦ TỤ BÙ 90kVAr - MCCB 250A",
        "TỦ TỔNG 1000A - 5 LỘ RA 3x250A",
        "TỦ TỔNG 1000A - 5 LỘ RA",
        "MẶT ĐÁY NGĂN CHỐNG TỔN THẤT",
    ):
        result = classify_text(raw_text, profile)
        assert result.category is CadTextCategory.DESCRIPTION, raw_text
        assert result.proposed_details is None, raw_text


@pytest.mark.parametrize(
    "raw_text, rule_id",
    [
        ("Q0", "symbol-device-tag"),
        ("Q1", "symbol-device-tag"),
        ("QF1", "symbol-device-tag"),
        ("KM1", "symbol-device-tag"),
        ("L1", "symbol-device-tag"),
        ("PE", "symbol-device-tag"),
        ("kWh", "symbol-unit-label"),
        ("kVAr", "symbol-unit-label"),
        ("kA", "symbol-unit-label"),
        ("LOGO", "symbol-unit-label"),
    ],
)
def test_classify_symbol_tag(profile, raw_text, rule_id):
    result = classify_text(raw_text, profile)
    assert result.category is CadTextCategory.SYMBOL_TAG
    assert result.matched_rule_id == rule_id
    assert result.proposed_details is None


@pytest.mark.parametrize(
    "raw_text, name, specification, product_code",
    [
        ("MCCB 3P 250A", "MCCB", "3P 250A", "DEMO-MCCB"),
        ("MCB 1P 16A", "MCB", "1P 16A", "DEMO-MCB"),
        ("Contactor 3P 25A 220V", "Contactor", "3P 25A 220V", "DEMO-CONTACTOR"),
        (
            "Đèn báo pha Ø22 220V",
            "Đèn báo pha",
            "Ø22 220V",
            "DEMO-INDICATOR",
        ),
        ("Khởi động từ 22kW", "Khởi động từ", "22kW", "DEMO-STARTER"),
        ("ABN/ABS/ABH250c", "ABN/ABS/ABH250c", "molded-case series", "DEMO-ABN250"),
        ("Bulon M8 tiếp địa tủ", "Bulon M8 tiếp địa tủ", "panel earth lug", "DEMO-LUG-M8"),
    ],
)
def test_classify_device_info_creates_pending_details(
    profile, raw_text, name, specification, product_code
):
    result = classify_text(raw_text, profile)
    assert result.category is CadTextCategory.DEVICE_INFO
    assert result.decoded_text == raw_text
    assert result.proposed_details is not None
    assert result.proposed_details.name == name
    assert result.proposed_details.specification == specification
    assert result.proposed_details.product_code == product_code
    assert result.proposed_details.unit == "cái"
    assert result.proposed_details.quantity == Decimal("1")
    assert result.proposed_details.missing_fields == ()


def test_classify_text_without_profile_is_never_device_info():
    profile = None
    result = classify_text("MCCB 3P 250A", profile)
    assert result.category is CadTextCategory.UNCLASSIFIED
    assert result.proposed_details is None


def test_classify_unclassified_leftovers(profile):
    for raw_text in ("CỘNG SUẤT TỦ", "XYZ unknown text", "MCCB", "MCB", "ABC"):
        result = classify_text(raw_text, profile)
        assert result.category is CadTextCategory.UNCLASSIFIED, raw_text
        assert result.matched_rule_id == ""
        assert result.proposed_details is None


def test_classify_text_preserves_raw_text():
    raw = r"{\fArial|b1;MẶT BÊN}"
    result = classify_text(raw, default_industrial_panel_profile())
    assert result.raw_text == raw
    assert result.decoded_text == "MẶT BÊN"
    assert result.category is CadTextCategory.DESCRIPTION


@pytest.mark.parametrize(
    "block_name, category, rule_id, detail_name",
    [
        ("DEN PHA DO", CadBlockCategory.DEVICE_BLOCK, "blk-den-pha-do", "Đèn báo pha đỏ"),
        ("ĐÈN PHA ĐỎ", CadBlockCategory.DEVICE_BLOCK, "blk-den-pha-do", "Đèn báo pha đỏ"),
        ("DEN PHA VANG", CadBlockCategory.DEVICE_BLOCK, "blk-den-pha-vang", None),
        ("DEN PHA XANH", CadBlockCategory.DEVICE_BLOCK, "blk-den-pha-xanh", None),
        ("DEN_PHA_XANH", CadBlockCategory.DEVICE_BLOCK, "blk-den-pha-xanh", None),
        ("FUSE-FRONT-TAIWAN", CadBlockCategory.DEVICE_BLOCK, "blk-fuse-front-taiwan", None),
        ("FUSE_BASE_123", CadBlockCategory.DEVICE_BLOCK, "blk-fuse-base", None),
        ("MS722", CadBlockCategory.DEVICE_BLOCK, "blk-ms722", "Khóa tủ MS722"),
        ("KHOA-TREO", CadBlockCategory.DEVICE_BLOCK, "blk-khoa-treo", None),
        ("HAND 1-1", CadBlockCategory.DEVICE_BLOCK, "blk-hand-1-1", None),
        ("BAN LE HL 012 B", CadBlockCategory.DEVICE_BLOCK, "blk-ban-le-hl012b", None),
        ("HL011-D", CadBlockCategory.DEVICE_BLOCK, "blk-ban-le-hl011d", None),
        ("PHIP-KEP-4PHASE-SIDE", CadBlockCategory.DEVICE_BLOCK, "blk-phip-kep-4phase-side", None),
    ],
)
def test_classify_geometric_device_blocks(profile, block_name, category, rule_id, detail_name):
    result = classify_block(block_name, profile)
    assert result.category is category
    assert result.matched_rule_id == rule_id
    assert result.proposed_details is not None
    assert result.proposed_details.quantity == Decimal("1")
    if detail_name is not None:
        assert result.proposed_details.name == detail_name
    assert result.block_name == block_name


@pytest.mark.parametrize("block_name", ["*U10", "*T1", "A$C123456", "A$C3D1611E9", " a$c123 "])
def test_classify_anonymous_block_is_not_guessed(profile, block_name):
    result = classify_block(block_name, profile)
    assert result.category is CadBlockCategory.ANONYMOUS_BLOCK
    assert result.matched_rule_id == ""
    assert result.proposed_details is None
    assert "không suy diễn" in result.reason


@pytest.mark.parametrize("block_name", ["KHUNG_TEN", "TITLE_BLOCK", "LOGO", "khung_ten"])
def test_classify_ignored_block_names(profile, block_name):
    result = classify_block(block_name, profile)
    assert result.category is CadBlockCategory.GRAPHICAL_OR_TITLE
    assert result.proposed_details is None


def test_classify_strange_block_is_unclassified(profile):
    result = classify_block("XYZ_UNKNOWN_BLOCK", profile)
    assert result.category is CadBlockCategory.UNCLASSIFIED
    assert result.proposed_details is None


def test_classify_block_without_profile_is_unclassified():
    result = classify_block("DEN PHA DO", None)
    assert result.category is CadBlockCategory.UNCLASSIFIED


@pytest.mark.parametrize(
    "klass, kwargs",
    [
        (
            BlockNameRule,
            {"rule_id": "", "pattern": "DENPHA"},
        ),
        (
            TextDeviceRule,
            {"rule_id": "", "pattern": "MCCB"},
        ),
        (
            BlockNameRule,
            {"rule_id": "x", "pattern": "("},
        ),
    ],
)
def test_rule_validation(klass, kwargs):
    with pytest.raises((ValueError,)):
        klass(**kwargs)


def test_profile_duplicate_rule_ids_rejected():
    rule = BlockNameRule("x", "DENPHA")
    with pytest.raises(ValueError):
        RecognitionProfile(
            name="p",
            block_rules=(rule, rule),
        )


def test_recognition_dataclasses_are_frozen():
    text = TextClassification(
        raw_text="Q1",
        decoded_text="Q1",
        category=CadTextCategory.SYMBOL_TAG,
        matched_rule_id="symbol-device-tag",
        proposed_details=None,
        reason="x",
    )
    block = BlockClassification(
        block_name="DEN PHA DO",
        category=CadBlockCategory.DEVICE_BLOCK,
        matched_rule_id="blk-den-pha-do",
        proposed_details=None,
        reason="x",
    )
    with pytest.raises(FrozenInstanceError):
        text.category = CadTextCategory.DEVICE_INFO  # type: ignore[assignment]
    with pytest.raises(FrozenInstanceError):
        block.category = CadBlockCategory.UNCLASSIFIED  # type: ignore[assignment]


def test_recognition_module_has_no_qt_dependency():
    import subprocess
    import sys

    code = (
        "import panelbom.core.recognition; "
        "import sys; print('PySide6' in sys.modules)"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "False"
