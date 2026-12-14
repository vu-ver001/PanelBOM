"""Kiểm thử trọn luồng nhận dạng trên bản vẽ hình học tổng hợp của C3.4.

Kịch bản: read_dxf -> select_region -> extract_candidates(profile)
-> xác nhận tất cả ứng viên -> check_conflicts -> build_verified_bom
-> export_bom_to_excel(require_final=True), đối chiếu với đáp án JSON.
"""

import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook

from panelbom.core.candidate_extractor import extract_candidates
from panelbom.core.conflict_checker import build_verified_bom, check_conflicts
from panelbom.core.dxf_reader import read_dxf
from panelbom.core.excel_exporter import export_bom_to_excel
from panelbom.core.models import (
    CadEntityType,
    SourceRole,
)
from panelbom.core.recognition import default_industrial_panel_profile
from panelbom.core.region_filter import (
    PanelRegion,
    Rectangle,
    select_region,
)

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests/fixtures/dxf/synthetic_geometric_panel_v1.dxf"
EXPECTED = ROOT / "tests/fixtures/expected/synthetic_geometric_panel_v1.json"


def load_expected():
    return json.loads(EXPECTED.read_text(encoding="utf-8"))


def _candidate_key(candidate):
    if candidate.source.entity_type is CadEntityType.INSERT:
        return ("block", candidate.source.block_name)
    return ("text", candidate.source.raw_text)


def _ignored_key(ignored):
    if ignored.source.entity_type is CadEntityType.INSERT:
        return ("block", ignored.source.block_name)
    return ("text", ignored.source.raw_text)


def test_recognition_flow_on_geometric_fixture(tmp_path):
    expected = load_expected()
    imported = read_dxf(FIXTURE)

    # Đọc DXF sạch: block định nghĩa chỉ chứa hình học cơ bản.
    assert imported.support.status.value == "no_known_blockers"
    assert imported.issues == ()
    assert dict(imported.modelspace_counts) == expected["modelspace_counts"]

    region = PanelRegion(
        "whole",
        "P1",
        imported.drawing,
        Rectangle(*expected["regions"][0]["bounds"]),
        SourceRole.PRIMARY,
    )
    selection = select_region(imported, region)
    assert len(selection.sources) == 25

    profile = default_industrial_panel_profile()
    result = extract_candidates(selection, profile=profile)

    extraction = expected["expected_extraction"]
    assert len(result.candidates) == extraction["candidate_count"]

    ignored_counts = Counter(ignored.category for ignored in result.ignored_sources)
    assert dict(ignored_counts) == extraction["ignored_by_category"]

    # Đối chiếu từng ứng viên với đáp án (không dựa vào handle do ezdxf cấp phát).
    oracle = {item["raw_text"] if "raw_text" in item else item["block_name"]: item
              for item in extraction["candidate_oracle"]}
    assert len(oracle) == extraction["candidate_count"]
    for candidate in result.candidates:
        entry = oracle[_candidate_key(candidate)[1]]
        details = candidate.details
        assert details.name == entry["name"], candidate.candidate_id
        assert details.product_code == entry["product_code"]
        assert details.specification == entry["specification"]
        assert details.unit == entry["unit"]
        assert details.quantity == Decimal(str(entry["quantity"]))
        assert candidate.status.value == "pending"

    # Đối chiếu từng nguồn bị bỏ qua với đáp án.
    ignored_oracle = {
        item["raw_text"] if "raw_text" in item else item["block_name"]: item
        for item in extraction["ignored_oracle"]
    }
    assert len(ignored_oracle) == len(result.ignored_sources)
    for ignored in result.ignored_sources:
        entry = ignored_oracle[_ignored_key(ignored)[1]]
        assert ignored.category == entry["category"], _ignored_key(ignored)[1]

    # Xác nhận tất cả ứng viên (tất cả nguồn PRIMARY, chi tiết đầy đủ).
    confirmed = [
        candidate.confirm(
            reviewed_by="integration-test",
            quantity_evidence=f"CAD handle {candidate.source.handle}",
        )
        for candidate in result.candidates
    ]
    assert all(item.status.value == "confirmed" for item in confirmed)

    # check_conflicts rồi build_verified_bom theo đúng thứ tự hạng mục.
    report = check_conflicts(confirmed)
    assert not report.has_blockers
    assert report.can_finalize

    bom = build_verified_bom(confirmed)
    assert bom.is_final
    assert bom.pending_count == 0
    assert len(bom.lines) == expected["expected_bom"]["line_count"]
    assert bom.total_quantity == Decimal(str(expected["expected_bom"]["total_quantity"]))

    by_code = {line.product_code: line for line in bom.lines}
    assert set(by_code) == {line["product_code"] for line in expected["expected_bom"]["lines"]}
    for entry in expected["expected_bom"]["lines"]:
        line = by_code[entry["product_code"]]
        assert line.name == entry["name"]
        assert line.specification == entry["specification"]
        assert line.unit == entry["unit"]
        assert line.quantity == Decimal(str(entry["quantity"]))

    # Xuất Excel yêu cầu bản xác nhận rồi mở lại kiểm tra nội dung.
    output = tmp_path / "synthetic_geometric_panel_v1_bom.xlsx"
    export_result = export_bom_to_excel(
        bom, output, drawing_info=imported.drawing, require_final=True
    )
    assert export_result.is_final
    assert export_result.lines_exported == len(bom.lines)
    assert export_result.total_quantity == bom.total_quantity

    workbook = load_workbook(output)
    assert workbook.sheetnames[0] == "BOM"
    sheet = workbook["BOM"]
    assert sheet.cell(row=5, column=2).value == "BẢN XÁC NHẬN"
    exported_codes = {
        sheet.cell(row=7 + index, column=2).value
        for index in range(1, len(bom.lines) + 1)
    }
    assert exported_codes == set(by_code)
