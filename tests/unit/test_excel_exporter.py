"""Protect Excel layout, cell types, formula defense, finality, and safe writes."""

import warnings
from decimal import Decimal

import pytest
from openpyxl import load_workbook
from openpyxl.workbook.workbook import Workbook

from panelbom.core.bom_builder import build_bom
from panelbom.core.conflict_checker import (
    ConflictFinding,
    ConflictKind,
    ConflictReport,
    ConflictSeverity,
)
from panelbom.core.excel_exporter import (
    ExcelExportError,
    ExcelExportResult,
    export_bom_to_excel,
)
from panelbom.core.models import (
    CadEntityType,
    DeviceCandidate,
    DeviceDetails,
    DrawingRevision,
    RawAttribute,
    SourceReference,
    SourceRole,
)

DRAWING = DrawingRevision("synthetic_panel_v1.dxf", "a" * 64)
BOM_HEADERS = (
    "STT",
    "Mã hàng",
    "Tên thiết bị",
    "Thông số",
    "Đơn vị",
    "Số lượng",
    "Căn cứ nguồn CAD",
)
PROVENANCE_HEADERS = (
    "Dòng BOM tham chiếu",
    "Handle CAD",
    "Layer",
    "Tọa độ WCS",
    "Người rà soát",
    "Căn cứ số lượng",
)
FINAL_STATUS = "BẢN XÁC NHẬN"
DRAFT_STATUS = "BẢN NHÁP — CÒN MỤC CHƯA XỬ LÝ"


def make_candidate(
    handle="A1",
    *,
    tag="Q1",
    panel_id="A",
    name="MCB",
    product_code="DEMO-MCB-16",
    specification="1P 16A",
    unit="cái",
    quantity="1",
    layer="DEMO_PRIMARY_A",
    position=(35, 60, 0),
):
    source = SourceReference(
        DRAWING,
        handle,
        CadEntityType.INSERT,
        layer,
        position,
        attributes=(RawAttribute("TAG", tag),),
        block_name="DEMO_DEVICE",
    )
    details = DeviceDetails(
        name=name,
        product_code=product_code,
        specification=specification,
        unit=unit,
        quantity=Decimal(quantity),
    )
    return DeviceCandidate(
        f"{panel_id}:{handle}", panel_id, source, SourceRole.PRIMARY, details
    )


def make_confirmed(
    handle="A1",
    *,
    tag="Q1",
    panel_id="A",
    name="MCB",
    product_code="DEMO-MCB-16",
    specification="1P 16A",
    unit="cái",
    quantity="1",
    layer="DEMO_PRIMARY_A",
    position=(35, 60, 0),
    reviewer="reviewer",
    evidence="one insertion",
):
    return make_candidate(
        handle,
        tag=tag,
        panel_id=panel_id,
        name=name,
        product_code=product_code,
        specification=specification,
        unit=unit,
        quantity=quantity,
        layer=layer,
        position=position,
    ).confirm(reviewed_by=reviewer, quantity_evidence=evidence)


def make_pending(handle="A2", *, tag="Q2", product_code="PENDING"):
    return make_candidate(
        handle,
        tag=tag,
        product_code=product_code,
        name="MCB",
        specification="1P 16A",
    )


def test_export_writes_bom_metadata_rows_and_numeric_quantities(tmp_path):
    bom = build_bom(
        [
            make_confirmed("A1", tag="Q1", quantity="1.5"),
            make_confirmed("A2", tag="Q2", quantity="2"),
            make_confirmed(
                "B0",
                tag="B0",
                product_code="DEMO-MCCB-50",
                specification="3P 50A",
                quantity="1",
                position=(0, 20, 0),
            ),
        ]
    )
    path = tmp_path / "bom.xlsx"

    result = export_bom_to_excel(bom, path, drawing_info=DRAWING)

    assert result == ExcelExportResult(
        path=path,
        lines_exported=2,
        total_quantity=Decimal("4.5"),
        is_final=True,
    )
    workbook = load_workbook(path)
    assert workbook.sheetnames == ["BOM", "TruyNguyon"]
    sheet = workbook["BOM"]
    assert sheet["A1"].value == "PanelBOM — Bảng BOM thiết bị"
    assert sheet["B2"].value == "A"
    assert sheet["B3"].value == DRAWING.name
    assert sheet["B4"].value == DRAWING.sha256
    assert sheet["B5"].value == FINAL_STATUS

    assert tuple(sheet.cell(7, column).value for column in range(1, 8)) == BOM_HEADERS
    assert sheet["A8"].value == 1
    assert sheet["B8"].value == "DEMO-MCB-16"
    assert sheet["C8"].value == "MCB"
    assert sheet["D8"].value == "1P 16A"
    assert sheet["E8"].value == "cái"
    assert sheet["F8"].value == 3.5
    assert sheet["F8"].data_type == "n"
    assert sheet["G8"].value == "Q1, Q2 (handles: A1, A2)"
    assert sheet["F9"].value == 1
    assert sheet["F9"].data_type == "n"
    assert sheet["G9"].value == "B0 (handles: B0)"
    for cell in (sheet["A8"], sheet["B8"], sheet["C8"], sheet["D8"], sheet["E8"], sheet["G8"]):
        assert cell.data_type != "f"
    assert workbook["TruyNguyon"]["B2"].value == FINAL_STATUS


def test_numeric_looking_text_still_exports_as_text(tmp_path):
    bom = build_bom(
        [
            make_confirmed(
                product_code="12345",
                name="001",
                specification="1E3",
                unit="0",
            )
        ]
    )
    path = tmp_path / "numeric-text.xlsx"

    export_bom_to_excel(bom, path)

    sheet = load_workbook(path)["BOM"]
    for cell in (sheet["B8"], sheet["C8"], sheet["D8"], sheet["E8"]):
        assert isinstance(cell.value, str)
        assert cell.data_type == "s"
    assert sheet["F8"].data_type == "n"


@pytest.mark.parametrize(
    "dangerous",
    [
        "=SUM(1,2)",
        "+SUM(1,2)",
        "-1+2",
        "@SUM(1,2)",
        "\t=SUM(1,2)",
    ],
)
def test_formula_like_text_is_written_as_literal_strings(tmp_path, dangerous):
    bom = build_bom(
        [
            make_confirmed(
                "A1",
                tag=dangerous,
                panel_id=dangerous,
                name=dangerous,
                product_code=dangerous,
                specification=dangerous,
                unit=dangerous,
                layer=dangerous,
                reviewer=dangerous,
                evidence=dangerous,
            )
        ]
    )
    path = tmp_path / "formula-text.xlsx"
    drawing = DrawingRevision(dangerous, "b" * 64)

    export_bom_to_excel(bom, path, drawing_info=drawing)

    workbook = load_workbook(path)
    for sheet in workbook.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                assert cell.data_type != "f"
    sheet = workbook["BOM"]
    for cell in (
        sheet["B2"],
        sheet["B3"],
        sheet["B8"],
        sheet["C8"],
        sheet["D8"],
        sheet["E8"],
    ):
        assert cell.value == dangerous
        assert cell.data_type == "s"
    assert sheet["G8"].value.startswith(dangerous.strip())
    assert sheet["G8"].data_type == "s"
    provenance = workbook["TruyNguyon"]
    for cell in (
        provenance["A5"],
        provenance["C5"],
        provenance["E5"],
        provenance["F5"],
    ):
        assert cell.value == dangerous
        assert cell.data_type == "s"
    assert provenance["B5"].data_type == "s"
    assert provenance["D5"].data_type == "s"


def test_carriage_return_prefixed_text_cannot_become_formula(tmp_path):
    dangerous = "\r=SUM(1,2)"
    bom = build_bom(
        [
            make_confirmed(
                tag=dangerous,
                name=dangerous,
                specification=dangerous,
                reviewer=dangerous,
                evidence=dangerous,
            )
        ]
    )
    path = tmp_path / "carriage-return.xlsx"

    export_bom_to_excel(bom, path)

    workbook = load_workbook(path)
    sheet = workbook["BOM"]
    assert sheet["C8"].data_type == "s"
    assert sheet["C8"].value.lstrip("\r\n").startswith("=")
    assert sheet["G8"].data_type == "s"
    assert sheet["G8"].value.lstrip("\r\n").startswith("=")
    provenance = workbook["TruyNguyon"]
    assert provenance["E5"].data_type == "s"
    assert provenance["E5"].value.lstrip("\r\n").startswith("=")
    assert provenance["F5"].data_type == "s"
    for worksheet in workbook.worksheets:
        for row in worksheet.iter_rows():
            for cell in row:
                assert cell.data_type != "f"


def test_draft_export_warns_on_both_sheets(tmp_path):
    bom = build_bom([make_confirmed(), make_pending()])
    assert bom.is_final is False
    path = tmp_path / "draft.xlsx"

    result = export_bom_to_excel(bom, path)

    assert result.is_final is False
    workbook = load_workbook(path)
    assert workbook["BOM"]["B5"].value == DRAFT_STATUS
    assert workbook["TruyNguyon"]["B2"].value == DRAFT_STATUS


def test_require_final_rejects_draft_without_creating_file(tmp_path):
    bom = build_bom([make_confirmed(), make_pending()])
    path = tmp_path / "must-be-final.xlsx"

    with pytest.raises(ValueError, match="final"):
        export_bom_to_excel(bom, path, require_final=True)

    assert not path.exists()
    assert list(tmp_path.iterdir()) == []


def test_empty_bom_exports_final_headers_without_rows(tmp_path):
    path = tmp_path / "empty.xlsx"

    result = export_bom_to_excel(build_bom(()), path)

    assert result.lines_exported == 0
    assert result.total_quantity == Decimal("0")
    assert result.is_final is True
    workbook = load_workbook(path)
    bom_sheet = workbook["BOM"]
    provenance = workbook["TruyNguyon"]
    assert bom_sheet["B2"].value == "Không có dòng BOM"
    assert bom_sheet["B3"].value == "Không cung cấp"
    assert bom_sheet["B4"].value == "Không cung cấp"
    assert bom_sheet["B5"].value == FINAL_STATUS
    assert bom_sheet.max_row == 7
    assert provenance.max_row == 4


def test_provenance_sheet_lists_every_contribution_in_order(tmp_path):
    bom = build_bom(
        [
            make_confirmed(
                "A1",
                tag="Q1",
                reviewer="reviewer-q1",
                evidence="one insertion Q1",
            ),
            make_confirmed(
                "A2",
                tag="Q2",
                quantity="2",
                position=(60, 60, 0),
                reviewer="reviewer-q2",
                evidence="two insertions Q2",
            ),
            make_confirmed(
                "B0",
                tag="B0",
                product_code="DEMO-MCCB-50",
                specification="3P 50A",
                position=(0, 20, 0),
                reviewer="reviewer-b0",
                evidence="one insertion B0",
            ),
        ]
    )
    path = tmp_path / "provenance.xlsx"

    export_bom_to_excel(bom, path)

    worksheet = load_workbook(path)["TruyNguyon"]
    assert tuple(
        worksheet.cell(4, column).value for column in range(1, 7)
    ) == PROVENANCE_HEADERS
    rows = [
        tuple(worksheet.cell(row, column).value for column in range(1, 7))
        for row in range(5, 8)
    ]
    assert rows == [
        (
            "DEMO-MCB-16",
            "A1",
            "DEMO_PRIMARY_A",
            "(35, 60, 0)",
            "reviewer-q1",
            "one insertion Q1",
        ),
        (
            "DEMO-MCB-16",
            "A2",
            "DEMO_PRIMARY_A",
            "(60, 60, 0)",
            "reviewer-q2",
            "two insertions Q2",
        ),
        (
            "DEMO-MCCB-50",
            "B0",
            "DEMO_PRIMARY_A",
            "(0, 20, 0)",
            "reviewer-b0",
            "one insertion B0",
        ),
    ]
    for row in range(5, 8):
        for column in range(1, 7):
            assert worksheet.cell(row, column).data_type == "s"


@pytest.mark.parametrize("filename", ["bom.csv", "bom.xls", "bom"])
def test_export_requires_xlsx_suffix(tmp_path, filename):
    with pytest.raises(ValueError, match="xlsx"):
        export_bom_to_excel(build_bom(()), tmp_path / filename)

    assert not (tmp_path / filename).exists()


def test_export_rejects_missing_parent_directory(tmp_path):
    path = tmp_path / "missing" / "bom.xlsx"

    with pytest.raises(ExcelExportError, match="directory"):
        export_bom_to_excel(build_bom(()), path)

    assert not path.parent.exists()


def test_export_rejects_directory_as_destination(tmp_path):
    folder = tmp_path / "folder.xlsx"
    folder.mkdir()

    with pytest.raises(ExcelExportError, match="directory"):
        export_bom_to_excel(build_bom(()), folder)


def test_export_rejects_invalid_argument_types(tmp_path):
    path = tmp_path / "bom.xlsx"
    with pytest.raises(TypeError, match="BomBuildResult"):
        export_bom_to_excel("not a BOM", path)
    with pytest.raises(TypeError, match="output_path"):
        export_bom_to_excel(build_bom(()), 42)
    with pytest.raises(TypeError, match="require_final"):
        export_bom_to_excel(build_bom(()), path, require_final=1)
    with pytest.raises(TypeError, match="drawing_info"):
        export_bom_to_excel(build_bom(()), path, drawing_info="drawing")


def test_save_failure_wraps_error_preserves_target_and_cleans_temp(tmp_path, monkeypatch):
    target = tmp_path / "bom.xlsx"
    target.write_bytes(b"original content")

    def fail_save(self, filename):
        raise OSError("simulated locked file")

    monkeypatch.setattr(Workbook, "save", fail_save)

    with pytest.raises(ExcelExportError, match="simulated locked file"):
        export_bom_to_excel(build_bom(()), target)

    assert target.read_bytes() == b"original content"
    assert [item.name for item in tmp_path.iterdir()] == ["bom.xlsx"]


def test_replace_failure_wraps_error_preserves_target_and_cleans_temp(
    tmp_path, monkeypatch
):
    target = tmp_path / "bom.xlsx"
    target.write_bytes(b"original content")

    def fail_replace(source, destination):
        raise OSError("simulated target lock")

    monkeypatch.setattr("panelbom.core.excel_exporter.os.replace", fail_replace)

    with pytest.raises(ExcelExportError, match="simulated target lock"):
        export_bom_to_excel(build_bom(()), target)

    assert target.read_bytes() == b"original content"
    assert [item.name for item in tmp_path.iterdir()] == ["bom.xlsx"]


def test_workbook_reopens_without_openpyxl_structure_warnings(tmp_path):
    path = tmp_path / "reopen.xlsx"
    export_bom_to_excel(build_bom([make_confirmed()]), path)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        workbook = load_workbook(path)

    assert caught == []
    assert workbook.sheetnames == ["BOM", "TruyNguyon"]


def _conflicting_bom():
    return build_bom(
        [
            make_confirmed(
                "A1", tag="Q1", product_code="DEMO-MCB-16", specification="1P 16A"
            ),
            make_confirmed(
                "A2", tag="Q2", product_code="DEMO-MCB-16", specification="2P 20A"
            ),
        ]
    )


def _blocking_report():
    return ConflictReport(
        findings=(
            ConflictFinding(
                kind=ConflictKind.DUPLICATE_TAG,
                severity=ConflictSeverity.BLOCKER,
                panel_id="A",
                message="Trùng TAG Q1 trong tủ A",
                candidate_ids=("A:A1",),
                handles=("A1",),
                tag="Q1",
            ),
        ),
        reconciliations=(),
        pending_count=0,
        confirmed_count=2,
        excluded_count=0,
    )


def _clean_report():
    return ConflictReport(
        findings=(),
        reconciliations=(),
        pending_count=0,
        confirmed_count=2,
        excluded_count=0,
    )


def test_require_final_blocks_when_bom_has_conflicts_without_creating_file(tmp_path):
    bom = _conflicting_bom()
    assert bom.conflicts
    path = tmp_path / "blocked-bom.xlsx"

    with pytest.raises(Exception):
        export_bom_to_excel(bom, path, require_final=True)

    assert not path.exists()
    assert list(tmp_path.iterdir()) == []


def test_require_final_blocks_when_conflict_report_has_blocker_without_creating_file(
    tmp_path,
):
    bom = build_bom([make_confirmed()])
    assert bom.is_final
    path = tmp_path / "blocked-report.xlsx"

    with pytest.raises(Exception):
        export_bom_to_excel(bom, path, require_final=True, conflict_report=_blocking_report())

    assert not path.exists()
    assert list(tmp_path.iterdir()) == []


def test_require_final_blocks_when_conflict_report_has_pending_without_creating_file(
    tmp_path,
):
    bom = build_bom([make_confirmed(), make_pending()])
    assert bom.is_final is False
    path = tmp_path / "blocked-pending.xlsx"

    with pytest.raises(Exception):
        export_bom_to_excel(bom, path, require_final=True, conflict_report=_clean_report())

    assert not path.exists()
    assert list(tmp_path.iterdir()) == []


def test_require_final_allows_clean_bom_and_clean_report(tmp_path):
    bom = build_bom([make_confirmed()])
    assert bom.is_final
    path = tmp_path / "allowed.xlsx"

    result = export_bom_to_excel(
        bom, path, require_final=True, conflict_report=_clean_report()
    )

    assert result.is_final is True
    assert path.exists()
    assert result.lines_exported == 1


def test_require_final_allows_clean_bom_without_report(tmp_path):
    bom = build_bom([make_confirmed()])
    assert bom.is_final
    path = tmp_path / "allowed-no-report.xlsx"

    result = export_bom_to_excel(bom, path, require_final=True)

    assert result.is_final is True
    assert path.exists()


def test_core_package_exports_excel_api():
    from panelbom.core import ExcelExportError as ExportedError
    from panelbom.core import ExcelExportResult as ExportedResult
    from panelbom.core import export_bom_to_excel as exported_export

    assert ExportedError is ExcelExportError
    assert ExportedResult is ExcelExportResult
    assert exported_export is export_bom_to_excel
