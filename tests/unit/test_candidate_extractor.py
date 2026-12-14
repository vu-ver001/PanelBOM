"""Protect the known INSERT template, source preservation, and missing-data gates."""

from decimal import Decimal

import pytest

from panelbom.core.candidate_extractor import (
    IgnoredSource,
    extract_candidates,
)
from panelbom.core.models import (
    CadEntityType,
    DeviceDetails,
    DrawingRevision,
    RawAttribute,
    ReviewStatus,
    SourceReference,
    SourceRole,
)
from panelbom.core.read_support import ImportBlockedError, ReadIssue
from panelbom.core.recognition import default_industrial_panel_profile
from panelbom.core.region_filter import PanelRegion, Rectangle, RegionSelection

DRAWING = DrawingRevision("demo.dxf", "a" * 64)
DEFAULT_ATTRIBUTES = {
    "TAG": "Q0",
    "DEVICE": "MCCB",
    "POLES": "3P",
    "RATING": "100A",
    "CODE": "DEMO-MCCB-100",
    "UNIT": "cái",
}


def attribute_set(**changes):
    values = dict(DEFAULT_ATTRIBUTES)
    values.update(changes)
    return tuple(RawAttribute(tag, text) for tag, text in values.items())


def insert_source(handle="A1", *, attributes=None, layer="DEVICES"):
    return SourceReference(
        drawing=DRAWING,
        handle=handle,
        entity_type=CadEntityType.INSERT,
        layer=layer,
        position=(5, 5, 0),
        attributes=attribute_set() if attributes is None else attributes,
        block_name="DEMO_DEVICE",
    )


def text_source(handle="B1", *, entity_type=CadEntityType.TEXT, raw_text="MCCB kWh"):
    return SourceReference(
        drawing=DRAWING,
        handle=handle,
        entity_type=entity_type,
        layer="NOTES",
        position=(5, 5, 0),
        raw_text=raw_text,
    )


def make_selection(sources, *, role=SourceRole.PRIMARY, issues=(), panel_id="A"):
    region = PanelRegion(
        "region-A", panel_id, DRAWING, Rectangle(0, 0, 10, 10), role
    )
    return RegionSelection(region, tuple(sources), tuple(issues))


def test_empty_selection_returns_empty_result():
    result = extract_candidates(make_selection([]))
    assert result.candidates == ()
    assert result.ignored_sources == ()
    assert isinstance(result.candidates, tuple)
    assert isinstance(result.ignored_sources, tuple)


def test_known_insert_maps_details_without_confirming():
    source = insert_source()
    result = extract_candidates(make_selection([source]))

    assert result.ignored_sources == ()
    candidate = result.candidates[0]
    assert candidate.candidate_id == "A:A1"
    assert candidate.panel_id == "A"
    assert candidate.source is source
    assert candidate.source_role is SourceRole.PRIMARY
    assert candidate.status is ReviewStatus.PENDING
    assert candidate.details == DeviceDetails(
        "MCCB", "DEMO-MCCB-100", "3P 100A", "cái", Decimal("1")
    )


def test_values_are_trimmed_but_source_text_is_unchanged():
    attributes = attribute_set(
        TAG=" Q0 ", DEVICE=" MCCB ", POLES=" 3P ", RATING=" 100A ",
        CODE=" DEMO-MCCB-100 ", UNIT=" cái ",
    )
    source = insert_source(attributes=attributes)
    candidate = extract_candidates(make_selection([source])).candidates[0]

    assert candidate.details == DeviceDetails(
        "MCCB", "DEMO-MCCB-100", "3P 100A", "cái", Decimal("1")
    )
    assert dict((item.tag, item.text) for item in source.attributes)["DEVICE"] == " MCCB "


def test_blank_rating_and_code_keep_candidate_pending_until_reviewed():
    source = insert_source(attributes=attribute_set(RATING="   ", CODE=""))
    candidate = extract_candidates(make_selection([source])).candidates[0]

    assert candidate.status is ReviewStatus.PENDING
    assert candidate.details.name == "MCCB"
    assert candidate.details.product_code == ""
    assert candidate.details.specification == ""
    assert candidate.details.unit == "cái"
    assert candidate.details.missing_fields == ("product_code", "specification")
    with pytest.raises(ValueError, match="product_code"):
        candidate.confirm(reviewed_by="reviewer", quantity_evidence="Q3 in A")


def test_blank_rating_does_not_fall_back_to_poles():
    source = insert_source(attributes=attribute_set(POLES="1P", RATING="", CODE=""))
    candidate = extract_candidates(make_selection([source])).candidates[0]

    assert candidate.details.specification == ""
    assert candidate.details.missing_fields == ("product_code", "specification")


@pytest.mark.parametrize("entity_type", [CadEntityType.TEXT, CadEntityType.MTEXT])
def test_free_text_is_ignored_with_a_reason(entity_type):
    source = text_source(entity_type=entity_type)
    result = extract_candidates(make_selection([source]))

    assert result.candidates == ()
    assert len(result.ignored_sources) == 1
    ignored = result.ignored_sources[0]
    assert ignored.source is source
    assert entity_type.value in ignored.reason
    assert "INSERT" in ignored.reason


@pytest.mark.parametrize("missing_tag", ["TAG", "DEVICE", "POLES", "RATING", "CODE", "UNIT"])
def test_insert_missing_a_template_attribute_is_ignored(missing_tag):
    attributes = tuple(item for item in attribute_set() if item.tag != missing_tag)
    source = insert_source(attributes=attributes)
    result = extract_candidates(make_selection([source]))

    assert result.candidates == ()
    assert len(result.ignored_sources) == 1
    assert missing_tag in result.ignored_sources[0].reason
    assert "missing" in result.ignored_sources[0].reason


def test_insert_with_duplicate_known_attribute_is_ignored():
    source = insert_source(
        attributes=attribute_set() + (RawAttribute("CODE", "SECOND-CODE"),)
    )
    result = extract_candidates(make_selection([source]))

    assert result.candidates == ()
    assert "duplicate" in result.ignored_sources[0].reason
    assert "CODE" in result.ignored_sources[0].reason


def test_extra_attributes_are_allowed_and_do_not_change_details():
    source = insert_source(
        attributes=attribute_set() + (RawAttribute("NOTE", "Not part of template"),)
    )
    result = extract_candidates(make_selection([source]))

    assert len(result.candidates) == 1
    assert result.ignored_sources == ()
    assert result.candidates[0].details.product_code == "DEMO-MCCB-100"


def test_mixed_sources_keep_order_identity_and_ignored_reasons():
    valid = insert_source(handle="A1")
    text = text_source(handle="B2")
    missing = insert_source(
        handle="C3", attributes=tuple(item for item in attribute_set() if item.tag != "UNIT")
    )
    result = extract_candidates(make_selection([valid, text, missing]))

    assert [candidate.source.handle for candidate in result.candidates] == ["A1"]
    assert result.candidates[0].source is valid
    assert [ignored.source.handle for ignored in result.ignored_sources] == ["B2", "C3"]
    assert result.ignored_sources[0].source is text
    assert result.ignored_sources[1].source is missing


def test_comparison_role_is_preserved_and_cannot_be_confirmed():
    source = insert_source()
    candidate = extract_candidates(
        make_selection([source], role=SourceRole.COMPARISON)
    ).candidates[0]

    assert candidate.source_role is SourceRole.COMPARISON
    with pytest.raises(ValueError, match="Comparison"):
        candidate.confirm(reviewed_by="reviewer", quantity_evidence="Comparison Q0")


def test_blocked_selection_is_rejected_before_sources_are_read():
    issues = (ReadIssue("paperspace_not_read", "Layout data was not read"),)
    with pytest.raises(ImportBlockedError, match="paperspace_not_read"):
        extract_candidates(make_selection([text_source()], issues=issues))


def test_wrong_input_type_is_rejected():
    with pytest.raises(TypeError, match="RegionSelection"):
        extract_candidates(object())


def test_selection_with_non_source_item_is_rejected():
    selection = make_selection([])
    invalid = RegionSelection(selection.region, (object(),), ())
    with pytest.raises(TypeError, match="SourceReference"):
        extract_candidates(invalid)


def test_panel_id_and_normalized_handle_form_candidate_id():
    source = insert_source(handle="abc")
    candidate = extract_candidates(
        make_selection([source], panel_id="PANEL-7")
    ).candidates[0]

    assert source.handle == "ABC"
    assert candidate.candidate_id == "PANEL-7:ABC"


def geometric_insert(handle, block_name, *, attributes=None, layer="DEVICES"):
    return SourceReference(
        drawing=DRAWING,
        handle=handle,
        entity_type=CadEntityType.INSERT,
        layer=layer,
        position=(5, 5, 0),
        attributes=attribute_set() if attributes is None else attributes,
        block_name=block_name,
    )


def test_ignored_source_two_arg_call_remains_compatible():
    source = text_source(handle="B1")
    ignored = IgnoredSource(source, "free text is not parsed")
    assert ignored.source is source
    assert ignored.reason == "free text is not parsed"
    assert ignored.category == ""


def test_ignored_source_category_is_recorded_with_profile():
    profile = default_industrial_panel_profile()
    source = text_source(handle="B2", raw_text="TỦ MẪU A - MCCB MCB công tơ")
    result = extract_candidates(
        make_selection([source]), profile=profile
    )
    assert result.candidates == ()
    assert len(result.ignored_sources) == 1
    ignored = result.ignored_sources[0]
    assert ignored.source is source
    assert ignored.category == "description"
    assert "mô tả/tiêu đề" in ignored.reason


def test_extract_candidates_with_profile_keeps_known_insert():
    profile = default_industrial_panel_profile()
    source = insert_source()
    result = extract_candidates(make_selection([source]), profile=profile)

    assert len(result.candidates) == 1
    assert result.ignored_sources == ()
    assert result.candidates[0].details == DeviceDetails(
        "MCCB", "DEMO-MCCB-100", "3P 100A", "cái", Decimal("1")
    )


def test_insert_missing_attribute_becomes_device_candidate_with_profile():
    profile = default_industrial_panel_profile()
    attributes = tuple(
        item for item in attribute_set() if item.tag != "UNIT"
    )
    source = geometric_insert(handle="C1", block_name="DEN PHA DO", attributes=attributes)
    result = extract_candidates(make_selection([source]), profile=profile)

    assert len(result.candidates) == 1
    assert result.ignored_sources == ()
    candidate = result.candidates[0]
    assert candidate.candidate_id == "A:C1"
    assert candidate.status is ReviewStatus.PENDING
    assert candidate.details == DeviceDetails(
        "Đèn báo pha đỏ", "DEMO-LIGHT-RED", "Ø22 220V", "cái", Decimal("1")
    )


def test_insert_missing_attribute_without_profile_stays_ignored():
    attributes = tuple(
        item for item in attribute_set() if item.tag != "UNIT"
    )
    source = geometric_insert(handle="C2", block_name="DEN PHA DO", attributes=attributes)
    result = extract_candidates(make_selection([source]))

    assert result.candidates == ()
    assert len(result.ignored_sources) == 1
    assert result.ignored_sources[0].category == ""
    assert "UNIT" in result.ignored_sources[0].reason


def test_insert_anonymous_block_ignored_with_category():
    profile = default_industrial_panel_profile()
    source = geometric_insert(handle="C3", block_name="*U81", attributes=())
    result = extract_candidates(make_selection([source]), profile=profile)

    assert result.candidates == ()
    assert len(result.ignored_sources) == 1
    ignored = result.ignored_sources[0]
    assert ignored.category == "anonymous_block"
    assert "không suy diễn" in ignored.reason


def test_insert_dollar_c_anonymous_block_ignored_with_category():
    profile = default_industrial_panel_profile()
    source = geometric_insert(handle="C4", block_name="A$C3D1611E9", attributes=())
    result = extract_candidates(make_selection([source]), profile=profile)

    assert result.candidates == ()
    assert result.ignored_sources[0].category == "anonymous_block"


def test_insert_strange_block_ignored_unclassified():
    profile = default_industrial_panel_profile()
    source = geometric_insert(handle="C5", block_name="XYZ_UNKNOWN_BLOCK", attributes=())
    result = extract_candidates(make_selection([source]), profile=profile)

    assert result.candidates == ()
    assert result.ignored_sources[0].category == "unclassified"


def test_text_device_info_becomes_candidate_with_profile():
    profile = default_industrial_panel_profile()
    source = text_source(handle="C6", raw_text="MCCB 3P 250A")
    result = extract_candidates(make_selection([source]), profile=profile)

    assert len(result.candidates) == 1
    assert result.ignored_sources == ()
    candidate = result.candidates[0]
    assert candidate.candidate_id == "A:C6"
    assert candidate.details == DeviceDetails(
        "MCCB", "DEMO-MCCB", "3P 250A", "cái", Decimal("1")
    )


def test_text_device_info_from_mtext_with_profile():
    profile = default_industrial_panel_profile()
    source = text_source(
        handle="C7",
        entity_type=CadEntityType.MTEXT,
        raw_text=r"{\fTimes New Roman|b0|i1;Đèn báo pha %%C22 220V}",
    )
    result = extract_candidates(make_selection([source]), profile=profile)

    assert len(result.candidates) == 1
    candidate = result.candidates[0]
    assert candidate.source.raw_text == source.raw_text  # raw text preserved
    assert candidate.details == DeviceDetails(
        "Đèn báo pha", "DEMO-INDICATOR", "Ø22 220V", "cái", Decimal("1")
    )


def test_text_symbol_tag_and_description_are_ignored_with_category():
    profile = default_industrial_panel_profile()
    symbol = text_source(handle="C8", raw_text="Q1")
    title = text_source(handle="C9", raw_text="TỦ TỔNG 1000A - 5 LỘ RA 3x250A")
    result = extract_candidates(
        make_selection([symbol, title]), profile=profile
    )

    assert result.candidates == ()
    categories = {ignored.category for ignored in result.ignored_sources}
    assert categories == {"symbol_tag", "description"}
    by_category = {ignored.category: ignored for ignored in result.ignored_sources}
    assert by_category["description"].source is title
    assert by_category["symbol_tag"].source is symbol


def test_text_leftovers_are_unclassified_without_candidate():
    profile = default_industrial_panel_profile()
    source = text_source(handle="CA", raw_text="CỘNG SUẤT TỦ MẪU")
    result = extract_candidates(make_selection([source]), profile=profile)

    assert result.candidates == ()
    ignored = result.ignored_sources[0]
    assert ignored.category == "unclassified"
    assert ignored.source is source


def test_extract_candidates_rejects_invalid_profile():
    with pytest.raises(TypeError, match="RecognitionProfile"):
        extract_candidates(make_selection([]), profile="not-a-profile")  # type: ignore[arg-type]
