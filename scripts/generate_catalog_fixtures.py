"""Generate synthetic catalog fixtures without using company material data."""

import argparse
import csv
from pathlib import Path

from openpyxl import Workbook

VIETNAMESE_HEADERS = (
    "mã hàng",
    "tên thiết bị",
    "hãng",
    "thông số",
    "đơn vị",
    "tên khác",
    "phân loại",
)
ENGLISH_HEADERS = (
    "part_no",
    "name",
    "manufacturer",
    "specification",
    "base_unit",
    "aliases",
    "category",
)
CATALOG_ROWS = (
    (
        "ABN103c 100A",
        "Aptomat MCCB 3P 100A",
        "Hyundai",
        "3P, 100A, 25kA",
        "cái",
        "MCCB 3P 100A;Aptomat 100A",
        "MCCB",
    ),
    (
        "ABS203c 150A",
        "Aptomat MCCB 3P 150A",
        "Hyundai",
        "3P, 150A, 35kA",
        "cái",
        "MCCB 3P 150A;ABN203c",
        "MCCB",
    ),
    (
        "MCB-1P-16A",
        "Aptomat MCB 1P 16A",
        "Schneider",
        "1P, 16A, 6kA",
        "cái",
        "MCB 16A;Aptomat 16A",
        "MCB",
    ),
    (
        "LC1D25",
        "Contactor 25A",
        "Schneider",
        "3P, 25A, cuộn coil 220V",
        "bộ",
        "Contactor 25A;Khởi động từ 25A",
        "Contactor",
    ),
    (
        "ĐP-220V",
        "Đèn báo pha 220V",
        "Schneider",
        "220V màu đỏ",
        "cái",
        "Đèn báo pha;Đèn báo đỏ",
        "Đèn báo",
    ),
    (
        "CC-10A",
        "Cầu chì ống 10A",
        "LS",
        "10A 500V",
        "cái",
        "Cầu chì;Fuse 10A",
        "Phụ kiện",
    ),
    (
        "KT-500",
        "Khóa tủ 500mm",
        "Rittal",
        "Tay nắm 500mm",
        "cái",
        "Khóa tủ;Tay nắm tủ",
        "Phụ kiện",
    ),
    (
        "CT-3P-100A",
        "Công tơ 3 pha 100A",
        "EMIC",
        "3 pha, 100A",
        "cái",
        "Đồng hồ điện;Công tơ điện",
        "Meter",
    ),
    (
        "BUS-40x5",
        "Thanh cái đồng 40x5",
        "Đông Á",
        "40x5mm",
        "m",
        "Thanh cái;Busbar đồng",
        "Busbar",
    ),
    (
        "DK-22",
        "Nút nhấn khẩn 22mm",
        "Schneider",
        "22mm",
        "cái",
        "Nút dừng khẩn;Emergency stop",
        "Phụ kiện",
    ),
    (
        "DC-24",
        "Đèn báo nguồn 24V",
        "Schneider",
        "24V xanh",
        "",
        "Đèn báo nguồn;Đèn xanh",
        "Đèn báo",
    ),
    (
        "TERM-2.5",
        "Đầu cos 2.5mm²",
        "Phoenix",
        "2.5mm²",
        "ea",
        "Đầu cos;Terminal 2.5",
        "Phụ kiện",
    ),
    (
        "FAN-220",
        "Quạt tản nhiệt 220V",
        "Hòa Phát",
        "120x120mm, 220V",
        "cái",
        "Quạt tủ;Quạt thông gió",
        "Phụ kiện",
    ),
)
ERROR_FIXTURES = {
    "invalid_missing_columns.csv": (
        "part_no;manufacturer\n"
        "ABN103c 100A;Hyundai\n"
    ),
    "invalid_duplicate_part_no.csv": (
        "part_no,name,manufacturer\n"
        "ABN103c 100A,Aptomat MCCB 3P 100A,Hyundai\n"
        "ABS203c 150A,Aptomat MCCB 3P 150A,Hyundai\n"
        "MCB-1P-16A,Aptomat MCB 1P 16A,Schneider\n"
        " abn103c 100a ,Aptomat MCCB 3P 100A (nhập trùng),Hyundai\n"
    ),
    "invalid_row_missing_part_no.csv": (
        "part_no,name,manufacturer\n"
        "ABN103c 100A,Aptomat MCCB 3P 100A,Hyundai\n"
        ",Aptomat thiếu mã hàng,Hyundai\n"
    ),
    "empty.csv": "",
    "header_only.csv": "part_no,name\n",
}


def write_csv_fixture(path: Path) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, delimiter=";")
        writer.writerow(VIETNAMESE_HEADERS)
        writer.writerows(CATALOG_ROWS)


def write_excel_fixture(path: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "DanhMuc"
    sheet.append(ENGLISH_HEADERS)
    for index, row in enumerate(CATALOG_ROWS):
        sheet.append(row)
        if index == 2:
            sheet.append(())  # Deliberately blank row to exercise skipping.
    workbook.save(path)


def write_error_fixtures(directory: Path) -> None:
    for name, content in ERROR_FIXTURES.items():
        (directory / name).write_text(content, encoding="utf-8")
    (directory / "invalid_utf8.csv").write_bytes(b"\xff\xfeinvalid-utf8\n")
    (directory / "invalid_workbook.xlsx").write_bytes(b"not an Excel workbook\n")


def generate(output_directory: Path) -> None:
    output_directory.mkdir(parents=True, exist_ok=True)
    targets = [
        output_directory / "sample_electrical_catalog.csv",
        output_directory / "sample_electrical_catalog.xlsx",
        *[output_directory / name for name in ERROR_FIXTURES],
        output_directory / "invalid_utf8.csv",
        output_directory / "invalid_workbook.xlsx",
    ]
    existing = [path for path in targets if path.exists()]
    if existing:
        names = ", ".join(path.name for path in existing)
        raise SystemExit(f"Refusing to overwrite existing fixtures: {names}")

    write_csv_fixture(targets[0])
    write_excel_fixture(targets[1])
    write_error_fixtures(output_directory)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("tests/fixtures/catalogs"),
        help="Directory for generated catalog fixtures.",
    )
    arguments = parser.parse_args()
    generate(arguments.output_dir)


if __name__ == "__main__":
    main()
