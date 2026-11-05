"""Protect region boundaries, revision matching and retained import warnings."""

from dataclasses import replace

import pytest

from panelbom.core.dxf_reader import DxfReadResult, ReadIssue
from panelbom.core.models import CadEntityType, DrawingRevision, SourceReference, SourceRole
from panelbom.core.region_filter import PanelRegion, Rectangle, select_region


@pytest.fixture
def region():
    return PanelRegion("region-A", "A", DrawingRevision("demo.dxf", "a" * 64),
                       Rectangle(0, 0, 10, 10), SourceRole.PRIMARY)


def source(region, x, y, *, handle="A1", layer="DEVICES", z=0):
    return SourceReference(region.drawing, handle, CadEntityType.TEXT, layer, (x, y, z),
                           raw_text="Source only")


def read_result(region, sources, issues=()):
    return DxfReadResult(region.drawing, "AC1032", 0, tuple(sources), (), tuple(issues))


@pytest.mark.parametrize("x,y,expected", [
    (0, 0, True), (10, 10, True), (0, 5, True), (5, 10, True),
    (10, 5, True), (5, 0, True), (5, 5, True),
    (-0.001, 5, False), (10.001, 5, False), (5, -0.001, False), (5, 10.001, False),
])
def test_edges_included_and_outside_points_excluded(region, x, y, expected):
    item = source(region, x, y)
    result = select_region(read_result(region, [item]), region)
    assert result.sources == ((item,) if expected else ())


@pytest.mark.parametrize("bounds", [
    (0, 0, 0, 10), (0, 0, 10, 0), (10, 0, 0, 10), (0, 10, 10, 0),
    (0, 0, float("nan"), 10), (0, float("inf"), 10, 20), (False, 0, 10, 10),
    ("0", 0, 10, 10), (0, 0, 10**1000, 10),
])
def test_invalid_rectangles_rejected(bounds):
    with pytest.raises(ValueError):
        Rectangle(*bounds)


def test_layers_are_optional_exact_and_immutable(region):
    items = [source(region, 5, 5, handle="1", layer="A"),
             source(region, 5, 5, handle="2", layer="B")]
    result = read_result(region, items)
    assert select_region(result, region).sources == tuple(items)
    names = ["A"]
    restricted = replace(region, layers=names)
    names.append("B")
    assert select_region(result, restricted).sources == (items[0],)
    assert not select_region(result, replace(region, layers=("a",))).sources
    assert select_region(result, replace(region, layers=("A", "B"))).sources == tuple(items)


@pytest.mark.parametrize("layers", [(), ("",), (" ",), (1,), "DEVICES", b"DEVICES"])
def test_bad_layer_filters_rejected(region, layers):
    with pytest.raises((ValueError, TypeError)):
        replace(region, layers=layers)


def test_revision_mismatch_rejected_even_for_empty_input(region):
    changed = replace(region, drawing=DrawingRevision("demo.dxf", "b" * 64))
    with pytest.raises(ValueError, match="different drawing revision"):
        select_region(read_result(region, []), changed)
    renamed = replace(region, drawing=DrawingRevision("renamed.dxf", "a" * 64))
    assert not select_region(read_result(region, []), renamed).sources


def test_mixed_revision_and_duplicate_sources_rejected_before_filtering(region):
    item = source(region, 100, 100)
    with pytest.raises(ValueError, match="duplicate"):
        select_region(read_result(region, [item, item]), region)
    foreign = replace(item, drawing=DrawingRevision("other.dxf", "b" * 64))
    with pytest.raises(ValueError, match="different drawing revision"):
        select_region(read_result(region, [foreign]), region)


def test_selection_keeps_order_identity_role_and_all_import_issues(region):
    items = [source(region, 3, 3, handle="2", z=999), source(region, 4, 4, handle="1")]
    issues = (ReadIssue("paperspace_not_read", "Not all data read"),)
    imported = read_result(region, items, issues)
    comparison = replace(region, role=SourceRole.COMPARISON)
    selected = select_region(imported, comparison)
    assert selected.sources == tuple(items)
    assert selected.sources[0] is items[0]
    assert selected.region.role is SourceRole.COMPARISON
    assert selected.read_issues == issues
    assert select_region(imported, replace(region, bounds=Rectangle(20, 20, 30, 30))).read_issues
    assert imported.sources == tuple(items)


def test_mutable_issue_collection_cannot_change_a_selection(region):
    issues = [ReadIssue("paperspace_not_read", "Not all data read")]
    imported = replace(read_result(region, []), issues=issues)
    selected = select_region(imported, region)
    issues.clear()
    assert selected.read_issues == (ReadIssue("paperspace_not_read", "Not all data read"),)


def test_shared_edge_requires_later_overlap_resolution(region):
    item = source(region, 10, 5)
    imported = read_result(region, [item])
    neighbor = replace(region, region_id="region-B", panel_id="B",
                       bounds=Rectangle(10, 0, 20, 10))
    assert select_region(imported, region).sources == (item,)
    assert select_region(imported, neighbor).sources == (item,)


@pytest.mark.parametrize("changes", [{"panel_id": " "}, {"region_id": ""}, {"role": "primary"}])
def test_invalid_region_metadata_rejected(region, changes):
    with pytest.raises((ValueError, TypeError)):
        replace(region, **changes)
