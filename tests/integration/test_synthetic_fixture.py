"""Validate saved and regenerated synthetic CAD against a handwritten oracle."""

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

import ezdxf
import pytest

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures"
GENERATOR = ROOT / "scripts" / "generate_sample_dxf.py"


@pytest.fixture(params=["saved", "regenerated"])
def drawing_path(request, tmp_path):
    if request.param == "saved":
        return FIXTURES / "dxf" / "synthetic_panel_v1.dxf"
    output = tmp_path / "regenerated.dxf"
    result = subprocess.run(
        [sys.executable, str(GENERATOR), "--output", str(output)],
        capture_output=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr.decode("utf-8", errors="replace")
    return output


def test_fixture_matches_handwritten_oracle(drawing_path):
    expected = json.loads(
        (FIXTURES / "expected" / "synthetic_panel_v1.json").read_text(encoding="utf-8")
    )
    document = ezdxf.readfile(drawing_path)
    audit = document.audit()
    assert not audit.errors and not audit.fixes
    assert document.dxfversion == expected["dxf_version"]
    modelspace = document.modelspace()
    assert Counter(entity.dxftype() for entity in modelspace) == expected["modelspace_counts"]

    actual = {}
    for entity in modelspace.query("INSERT"):
        assert entity.dxf.name == "DEMO_DEVICE"
        assert len(entity.attribs) == expected["attributes_per_insert"]
        attributes = {item.dxf.tag: item.dxf.text for item in entity.attribs}
        key = (entity.dxf.layer, attributes["TAG"])
        assert key not in actual, f"Fixture identity collision: {key}"
        actual[key] = (list(entity.dxf.insert), attributes)
    oracle = {
        (row["layer"], row["attributes"]["TAG"]): (row["position"], row["attributes"])
        for row in expected["occurrences"]
    }
    assert actual == oracle

    for region in expected["regions"]:
        xmin, ymin, xmax, ymax = region["bounds"]
        selected = {
            tag for (layer, tag), (point, _) in actual.items()
            if layer == region["layer"]
            and xmin <= point[0] <= xmax and ymin <= point[1] <= ymax
        }
        assert selected == set(region["expected_tags"])

    # Only the explicitly reviewed occurrences contribute in this hypothetical scenario.
    review = expected["manual_review_scenario"]
    confirmed = [actual[("DEMO_PRIMARY_A", tag)][1] for tag in review["confirmed_tags"]]
    assert Counter(row["CODE"] for row in confirmed) == (
        review["expected_confirmed_quantities_by_code"]
    )
    missing = actual[("DEMO_PRIMARY_A", "Q3")][1]
    assert missing["RATING"] == missing["CODE"] == ""
    assert review["pending_tags"] == ["Q3"]
    assert review["final_export_allowed"] is False
    assert Counter(e.dxf.text for e in modelspace.query("TEXT")) == Counter(expected["texts"])
    assert [e.text for e in modelspace.query("MTEXT")] == [expected["raw_mtext"]]


def test_generator_preserves_existing_file(tmp_path):
    output = tmp_path / "existing.dxf"
    sentinel = b"Existing contents must survive, even if this is not a valid drawing."
    output.write_bytes(sentinel)
    result = subprocess.run(
        [sys.executable, str(GENERATOR), "--output", str(output)],
        capture_output=True, timeout=30,
    )
    assert result.returncode == 2
    assert b"Output already exists" in result.stderr
    assert output.read_bytes() == sentinel
