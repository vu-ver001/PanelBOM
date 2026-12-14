"""Write a BOM and its review provenance to a safe, reopenable Excel workbook."""

import os
import tempfile
from dataclasses import dataclass
from decimal import Decimal
from math import isfinite
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.worksheet import Worksheet

from panelbom.core.bom_builder import BomBuildResult, BomLine
from panelbom.core.conflict_checker import ConflictBlockingError, ConflictReport
from panelbom.core.models import DrawingRevision

BOM_SHEET = "BOM"
PROVENANCE_SHEET = "TruyNguyon"
FINAL_STATUS = "BẢN XÁC NHẬN"
DRAFT_STATUS = "BẢN NHÁP — CÒN MỤC CHƯA XỬ LÝ"
BOM_HEADER_ROW = 7
PROVENANCE_HEADER_ROW = 4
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
_SHEET_FILL = PatternFill("solid", fgColor="D9E1F2")
_DRAFT_FILL = PatternFill("solid", fgColor="FFEB9C")
_FINAL_FILL = PatternFill("solid", fgColor="C6EFCE")


class ExcelExportError(RuntimeError):
    """Raised when the requested workbook cannot be written safely."""


@dataclass(frozen=True)
class ExcelExportResult:
    """Summary of a successfully written workbook."""

    path: Path
    lines_exported: int
    total_quantity: Decimal
    is_final: bool

    def __post_init__(self) -> None:
        if not isinstance(self.path, (str, Path)):
            raise TypeError("path must be a path or text")
        object.__setattr__(self, "path", Path(self.path))
        if isinstance(self.lines_exported, bool) or not isinstance(self.lines_exported, int):
            raise TypeError("lines_exported must be an integer")
        if self.lines_exported < 0:
            raise ValueError("lines_exported must not be negative")
        if not isinstance(self.total_quantity, Decimal):
            raise TypeError("total_quantity must be a Decimal")
        if not self.total_quantity.is_finite() or self.total_quantity < 0:
            raise ValueError("total_quantity must be finite and nonnegative")
        if not isinstance(self.is_final, bool):
            raise TypeError("is_final must be a boolean")


def _text_cell(sheet: Worksheet, row: int, column: int, value: str) -> None:
    """Write text explicitly as a string so Excel never interprets a formula."""
    if not isinstance(value, str):
        raise TypeError("Excel text cells require a string value")
    cell = sheet.cell(row=row, column=column)
    cell.value = value
    cell.data_type = "s"


def _number_cell(sheet: Worksheet, row: int, column: int, value: int | float) -> None:
    cell = sheet.cell(row=row, column=column)
    cell.value = value
    cell.data_type = "n"
    cell.number_format = "#,##0.###############"


def _excel_quantity(quantity: Decimal) -> int | float:
    if quantity == quantity.to_integral_value():
        return int(quantity)
    number = float(quantity)
    if not isfinite(number):
        raise ExcelExportError("Quantity is too large to represent as an Excel number")
    return number


def _coordinate(value: float) -> str:
    if float(value).is_integer():
        return str(int(value))
    return format(value, ".15g")


def _wcs_text(position: tuple[float, float, float]) -> str:
    x, y, z = position
    return f"({_coordinate(x)}, {_coordinate(y)}, {_coordinate(z)})"


def _source_summary(line: BomLine) -> str:
    tags = []
    handles = []
    for item in line.contributions:
        source = item.candidate.source
        handles.append(source.handle)
        tag = next(
            (
                attribute.text.strip()
                for attribute in source.attributes
                if attribute.tag.strip().upper() == "TAG" and attribute.text.strip()
            ),
            "",
        )
        if tag:
            tags.append(tag)
    if len(tags) == len(handles):
        return f"{', '.join(tags)} (handles: {', '.join(handles)})"
    return f"handles: {', '.join(handles)}"


def _panel_label(bom: BomBuildResult) -> str:
    panels = tuple(dict.fromkeys(line.panel_id for line in bom.lines))
    if not panels:
        return "Không có dòng BOM"
    if len(panels) == 1:
        return panels[0]
    return "Nhiều tủ: " + ", ".join(panels)


def _write_header(sheet: Worksheet, row: int, headers: tuple[str, ...]) -> None:
    for column, header in enumerate(headers, start=1):
        _text_cell(sheet, row, column, header)
        cell = sheet.cell(row=row, column=column)
        cell.font = Font(bold=True)
        cell.fill = _SHEET_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center")


def _write_status(
    sheet: Worksheet,
    row: int,
    label_column: int,
    status_column: int,
    bom: BomBuildResult,
) -> None:
    _text_cell(sheet, row, label_column, "Trạng thái xuất")
    _text_cell(
        sheet, row, status_column, FINAL_STATUS if bom.is_final else DRAFT_STATUS
    )
    cell = sheet.cell(row=row, column=status_column)
    cell.font = Font(bold=True)
    cell.fill = _FINAL_FILL if bom.is_final else _DRAFT_FILL


def _write_bom_sheet(
    sheet: Worksheet, bom: BomBuildResult, drawing_info: DrawingRevision | None
) -> None:
    sheet.title = BOM_SHEET
    _text_cell(sheet, 1, 1, "PanelBOM — Bảng BOM thiết bị")
    sheet["A1"].font = Font(bold=True, size=14)
    _text_cell(sheet, 2, 1, "Tên tủ")
    _text_cell(sheet, 2, 2, _panel_label(bom))
    _text_cell(sheet, 3, 1, "Bản vẽ nguồn")
    _text_cell(sheet, 3, 2, drawing_info.name if drawing_info else "Không cung cấp")
    _text_cell(sheet, 4, 1, "SHA-256 bản vẽ")
    _text_cell(sheet, 4, 2, drawing_info.sha256 if drawing_info else "Không cung cấp")
    for row in range(2, 5):
        sheet.cell(row=row, column=1).font = Font(bold=True)
    _write_status(sheet, 5, 1, 2, bom)

    _write_header(sheet, BOM_HEADER_ROW, BOM_HEADERS)
    for index, line in enumerate(bom.lines, start=1):
        row = BOM_HEADER_ROW + index
        _number_cell(sheet, row, 1, index)
        _text_cell(sheet, row, 2, line.product_code)
        _text_cell(sheet, row, 3, line.name)
        _text_cell(sheet, row, 4, line.specification)
        _text_cell(sheet, row, 5, line.unit)
        _number_cell(sheet, row, 6, _excel_quantity(line.quantity))
        _text_cell(sheet, row, 7, _source_summary(line))

    widths = (7, 22, 24, 26, 10, 13, 48)
    for column, width in enumerate(widths, start=1):
        sheet.column_dimensions[chr(64 + column)].width = width
    sheet.freeze_panes = f"A{BOM_HEADER_ROW + 1}"
    sheet.sheet_view.showGridLines = False


def _write_provenance_sheet(
    sheet: Worksheet, bom: BomBuildResult
) -> None:
    sheet.title = PROVENANCE_SHEET
    _text_cell(sheet, 1, 1, "Truy nguyên nguồn gốc — PanelBOM")
    sheet["A1"].font = Font(bold=True, size=14)
    _write_status(sheet, 2, 1, 2, bom)
    _write_header(sheet, PROVENANCE_HEADER_ROW, PROVENANCE_HEADERS)

    row = PROVENANCE_HEADER_ROW + 1
    for line in bom.lines:
        for item in line.contributions:
            source = item.candidate.source
            _text_cell(sheet, row, 1, line.product_code)
            _text_cell(sheet, row, 2, source.handle)
            _text_cell(sheet, row, 3, source.layer)
            _text_cell(sheet, row, 4, _wcs_text(source.position))
            _text_cell(sheet, row, 5, item.reviewed_by)
            _text_cell(sheet, row, 6, item.quantity_evidence)
            row += 1

    widths = (24, 16, 24, 22, 22, 44)
    for column, width in enumerate(widths, start=1):
        sheet.column_dimensions[chr(64 + column)].width = width
    sheet.freeze_panes = f"A{PROVENANCE_HEADER_ROW + 1}"
    sheet.sheet_view.showGridLines = False


def _build_workbook(
    bom: BomBuildResult, drawing_info: DrawingRevision | None
) -> Workbook:
    workbook = Workbook()
    bom_sheet = workbook.active
    _write_bom_sheet(bom_sheet, bom, drawing_info)
    _write_provenance_sheet(workbook.create_sheet(), bom)
    return workbook


def _destination_path(output_path: str | Path) -> Path:
    if not isinstance(output_path, (str, Path)):
        raise TypeError("output_path must be a path or text")
    destination = Path(output_path)
    if destination.suffix.lower() != ".xlsx":
        raise ValueError("output_path must end with .xlsx")
    if destination.exists() and destination.is_dir():
        raise ExcelExportError(f"Output path is a directory: {destination}")
    parent = destination.parent
    if not parent.exists() or not parent.is_dir():
        raise ExcelExportError(f"Output directory does not exist: {parent}")
    return destination


def _save_atomically(workbook: Workbook, destination: Path) -> None:
    temp_path: Path | None = None
    try:
        try:
            descriptor, temp_name = tempfile.mkstemp(
                prefix=f".{destination.stem}-",
                suffix=".xlsx",
                dir=destination.parent,
            )
            os.close(descriptor)
        except OSError as error:
            raise ExcelExportError(
                f"Could not create a temporary Excel file next to {destination}: {error}"
            ) from error
        temp_path = Path(temp_name)
        try:
            workbook.save(temp_path)
            os.replace(temp_path, destination)
            temp_path = None
        except OSError as error:
            raise ExcelExportError(
                f"Could not write Excel file to {destination}: {error}"
            ) from error
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass


def export_bom_to_excel(
    bom: BomBuildResult,
    output_path: str | Path,
    drawing_info: DrawingRevision | None = None,
    require_final: bool = False,
    conflict_report: ConflictReport | None = None,
) -> ExcelExportResult:
    """Write a BOM workbook atomically and return its export summary.

    Text values from CAD and reviewers are always written as explicit string
    cells, preventing Excel from executing formula-like content. A draft BOM
    remains exportable unless ``require_final`` is true.

    When ``require_final`` is true, the export is rejected before any file is
    created if the BOM still has pending items, if ``bom.conflicts`` is
    non-empty, or if ``conflict_report`` is provided and cannot finalize.
    """
    if not isinstance(bom, BomBuildResult):
        raise TypeError("bom must be a BomBuildResult")
    if not isinstance(require_final, bool):
        raise TypeError("require_final must be a boolean")
    if conflict_report is not None and not isinstance(conflict_report, ConflictReport):
        raise TypeError("conflict_report must be a ConflictReport or None")
    if drawing_info is not None and not isinstance(drawing_info, DrawingRevision):
        raise TypeError("drawing_info must be a DrawingRevision or None")

    destination = _destination_path(output_path)
    if require_final and not bom.is_final:
        raise ValueError(
            "Cannot export a final workbook while the BOM still has pending items"
        )
    if require_final and bom.conflicts:
        raise ConflictBlockingError(
            "Không thể xuất BOM xác nhận vì còn mâu thuẫn trong BOM: "
            + "; ".join(bom.conflicts),
            report=conflict_report,
        )
    if (
        require_final
        and conflict_report is not None
        and not conflict_report.can_finalize
    ):
        raise ConflictBlockingError(
            "Không thể xuất BOM xác nhận vì báo cáo mâu thuẫn chưa đủ điều kiện chốt",
            report=conflict_report,
        )

    workbook = _build_workbook(bom, drawing_info)
    _save_atomically(workbook, destination)
    return ExcelExportResult(
        path=destination,
        lines_exported=len(bom.lines),
        total_quantity=bom.total_quantity,
        is_final=bom.is_final,
    )


__all__ = [
    "BOM_SHEET",
    "DRAFT_STATUS",
    "ExcelExportError",
    "ExcelExportResult",
    "FINAL_STATUS",
    "PROVENANCE_SHEET",
    "export_bom_to_excel",
]
