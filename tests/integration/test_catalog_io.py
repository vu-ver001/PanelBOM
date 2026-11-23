"""Exercise complete catalog fixtures, cross-format parity, and failure paths."""

import hashlib
import subprocess
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from panelbom.core.catalog_io import (
    Catalog,
    CatalogDuplicateError,
    CatalogEmptyError,
    CatalogFormatError,
    CatalogRowError,
    load_catalog,
)

ROOT = Path(__file__).resolve().parents[2]
CATALOG_DIR = ROOT / "tests/fixtures/catalogs"
CSV_PATH = CATALOG_DIR / "sample_electrical_catalog.csv"
XLSX_PATH = CATALOG_DIR / "sample_electrical_catalog.xlsx"


@pytest.fixture(scope="module")
def csv_catalog() -> Catalog:
    return load_catalog(CSV_PATH)


@pytest.fixture(scope="module")
def excel_catalog() -> Catalog:
    return load_catalog(XLSX_PATH)


def test_csv_fixture_keeps_utf8_bom_and_semicolon_header() -> None:
    raw = CSV_PATH.read_bytes()

    assert raw.startswith(b"\xef\xbb\xbf")
    header = raw.decode("utf-8-sig").splitlines()[0]
    assert header.startswith("mã hàng;tên thiết bị;hãng;")


def test_csv_fixture_loads_every_item(csv_catalog: Catalog) -> None:
    assert csv_catalog.item_count == 13
    assert csv_catalog.source_path == CSV_PATH
    assert csv_catalog.source_sha256 == hashlib.sha256(CSV_PATH.read_bytes()).hexdigest()
    assert len(csv_catalog.items) == csv_catalog.item_count


def test_excel_fixture_loads_the_same_items(excel_catalog: Catalog, csv_catalog: Catalog) -> None:
    assert excel_catalog.item_count == 13
    assert excel_catalog.items == csv_catalog.items
    assert excel_catalog.source_path == XLSX_PATH
    assert excel_catalog.source_sha256 == hashlib.sha256(XLSX_PATH.read_bytes()).hexdigest()


def test_part_number_lookup_is_case_insensitive(csv_catalog: Catalog) -> None:
    item = csv_catalog.get("ABN103c 100A")

    assert item is not None
    assert item.part_no == "ABN103c 100A"
    assert item.name == "Aptomat MCCB 3P 100A"
    assert item.manufacturer == "Hyundai"
    assert item.specification == "3P, 100A, 25kA"
    assert item.category == "MCCB"
    assert csv_catalog.get("  abn103c 100a  ") is item
    assert "ABN103C 100A" in csv_catalog
    assert "missing-part" not in csv_catalog
    assert csv_catalog.get("missing-part") is None


def test_alias_lookup_finds_mccb_and_other_equipment(csv_catalog: Catalog) -> None:
    mccb = csv_catalog.find_by_alias("MCCB 3P 100A")
    assert len(mccb) == 1
    assert mccb[0].part_no == "ABN103c 100A"

    mccb_150 = csv_catalog.find_by_alias("mccb 3p 150a")
    assert len(mccb_150) == 1
    assert mccb_150[0].part_no == "ABS203c 150A"

    contactor = csv_catalog.find_by_alias("Khởi động từ 25A")
    assert len(contactor) == 1
    assert contactor[0].part_no == "LC1D25"

    assert csv_catalog.find_by_alias("không có bí danh này") == ()


def test_units_are_normalized_in_both_formats(csv_catalog: Catalog, excel_catalog: Catalog) -> None:
    for catalog in (csv_catalog, excel_catalog):
        assert catalog.get("ABN103c 100A").base_unit == "PCS"  # type: ignore[union-attr]
        assert catalog.get("LC1D25").base_unit == "SET"  # type: ignore[union-attr]
        assert catalog.get("BUS-40x5").base_unit == "M"  # type: ignore[union-attr]
        assert catalog.get("DC-24").base_unit == "PCS"  # type: ignore[union-attr]
        assert catalog.get("TERM-2.5").base_unit == "PCS"  # type: ignore[union-attr]


def test_fixture_contains_electrical_equipment_categories(csv_catalog: Catalog) -> None:
    expected = {
        "ABN103c 100A": ("MCCB", "Hyundai"),
        "ABS203c 150A": ("MCCB", "Hyundai"),
        "MCB-1P-16A": ("MCB", "Schneider"),
        "LC1D25": ("Contactor", "Schneider"),
        "ĐP-220V": ("Đèn báo", "Schneider"),
        "CC-10A": ("Phụ kiện", "LS"),
        "KT-500": ("Phụ kiện", "Rittal"),
        "CT-3P-100A": ("Meter", "EMIC"),
        "BUS-40x5": ("Busbar", "Đông Á"),
        "DK-22": ("Phụ kiện", "Schneider"),
        "DC-24": ("Đèn báo", "Schneider"),
        "TERM-2.5": ("Phụ kiện", "Phoenix"),
        "FAN-220": ("Phụ kiện", "Hòa Phát"),
    }
    for part_no, (category, manufacturer) in expected.items():
        item = csv_catalog.get(part_no)
        assert item is not None
        assert item.category == category
        assert item.manufacturer == manufacturer


def test_catalog_and_items_are_immutable(csv_catalog: Catalog) -> None:
    assert isinstance(csv_catalog.items, tuple)
    with pytest.raises(FrozenInstanceError):
        csv_catalog.items[0].name = "Khác"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        csv_catalog.source_sha256 = "b" * 64  # type: ignore[misc]


def test_duplicate_fixture_reports_code_and_one_indexed_rows() -> None:
    with pytest.raises(CatalogDuplicateError) as raised:
        load_catalog(CATALOG_DIR / "invalid_duplicate_part_no.csv")

    error = raised.value
    assert error.part_no == "ABN103c 100A"
    assert error.row_numbers == (2, 5)
    assert "ABN103c 100A" in str(error)
    assert "dòng 2, 5" in str(error)


def test_missing_columns_fixture_is_reported() -> None:
    with pytest.raises(CatalogFormatError) as raised:
        load_catalog(CATALOG_DIR / "invalid_missing_columns.csv")

    assert raised.value.missing_columns == ("name",)


def test_row_error_fixture_reports_the_row_number() -> None:
    with pytest.raises(CatalogRowError) as raised:
        load_catalog(CATALOG_DIR / "invalid_row_missing_part_no.csv")

    assert raised.value.row_number == 3
    assert raised.value.missing_fields == ("part_no",)


@pytest.mark.parametrize("name", ["empty.csv", "header_only.csv"])
def test_empty_fixtures_are_reported(name: str) -> None:
    with pytest.raises(CatalogEmptyError):
        load_catalog(CATALOG_DIR / name)


def test_invalid_encoding_fixture_is_reported() -> None:
    with pytest.raises(CatalogFormatError, match="UTF-8"):
        load_catalog(CATALOG_DIR / "invalid_utf8.csv")


def test_corrupt_excel_fixture_is_reported() -> None:
    with pytest.raises(CatalogFormatError, match="Excel"):
        load_catalog(CATALOG_DIR / "invalid_workbook.xlsx")


def test_unsupported_catalog_extension_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "catalog.txt"
    path.write_text("part_no,name\nX,Y\n", encoding="utf-8")

    with pytest.raises(CatalogFormatError, match="không được hỗ trợ"):
        load_catalog(path)


def test_fixture_generator_recreates_equivalent_catalogs(tmp_path: Path) -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/generate_catalog_fixtures.py"),
            "--output-dir",
            str(tmp_path),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    regenerated_csv = load_catalog(tmp_path / "sample_electrical_catalog.csv")
    regenerated_xlsx = load_catalog(tmp_path / "sample_electrical_catalog.xlsx")
    assert regenerated_csv.items == load_catalog(CSV_PATH).items
    assert regenerated_xlsx.items == load_catalog(XLSX_PATH).items
