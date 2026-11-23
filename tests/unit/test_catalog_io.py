"""Validate catalog models, normalization, loaders, and structured errors."""

import hashlib
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest
from openpyxl import Workbook

from panelbom.core import catalog_io
from panelbom.core.catalog_io import (
    Catalog,
    CatalogDuplicateError,
    CatalogEmptyError,
    CatalogFileNotFoundError,
    CatalogFormatError,
    CatalogItem,
    CatalogRowError,
    load_catalog,
    load_catalog_from_csv,
    load_catalog_from_excel,
)

COMMA_CSV = (
    "part_no,name,manufacturer,specification,base_unit,aliases,category\n"
    'ABN103c 100A,Aptomat MCCB 3P 100A,Hyundai,"3P, 100A, 25kA",cái,'
    "MCCB 3P 100A;ABN103c,MCCB\n"
    "LC1D25,Contactor 25A,Schneider,3P 25A,bộ,Contactor 25A,Contactor\n"
)


def write_csv(
    tmp_path: Path,
    content: str,
    *,
    name: str = "catalog.csv",
    encoding: str = "utf-8",
) -> Path:
    path = tmp_path / name
    path.write_text(content, encoding=encoding, newline="")
    return path


def make_workbook(path: Path, rows: list[tuple[object, ...]]) -> Path:
    workbook = Workbook()
    sheet = workbook.active
    for row in rows:
        sheet.append(row)
    workbook.save(path)
    return path


def test_catalog_item_normalizes_text_unit_and_aliases() -> None:
    item = CatalogItem(
        part_no="  ABN103c 100A  ",
        name="  Aptomat MCCB 3P 100A  ",
        manufacturer="  Hyundai  ",
        specification="  3P, 100A  ",
        base_unit="Cái",
        aliases=[" MCCB 3P 100A ", "mccb 3p 100a", "Aptomat 100A"],
        category="  MCCB  ",
    )

    assert item.part_no == "ABN103c 100A"
    assert item.name == "Aptomat MCCB 3P 100A"
    assert item.manufacturer == "Hyundai"
    assert item.specification == "3P, 100A"
    assert item.base_unit == "PCS"
    assert item.aliases == ("MCCB 3P 100A", "Aptomat 100A")
    assert item.category == "MCCB"


def test_catalog_item_defaults_optional_fields_and_unit() -> None:
    item = CatalogItem("MCB-16", "MCB 16A")

    assert item.manufacturer == ""
    assert item.specification == ""
    assert item.base_unit == "PCS"
    assert item.aliases == ()
    assert item.category == ""


@pytest.mark.parametrize(
    ("raw_unit", "expected"),
    [
        ("cái", "PCS"),
        ("Cái", "PCS"),
        ("CAI", "PCS"),
        ("c/c", "PCS"),
        ("pcs", "PCS"),
        ("PCS", "PCS"),
        ("ea", "PCS"),
        ("", "PCS"),
        ("bộ", "SET"),
        ("Bộ", "SET"),
        ("set", "SET"),
        ("SET", "SET"),
        ("m", "M"),
        ("mét", "M"),
        ("meter", "M"),
        ("kg", "KG"),
    ],
)
def test_catalog_item_normalizes_base_unit(raw_unit: str, expected: str) -> None:
    assert CatalogItem("X", "Y", base_unit=raw_unit).base_unit == expected


@pytest.mark.parametrize("field_name", ["part_no", "name"])
def test_catalog_item_rejects_blank_required_text(field_name: str) -> None:
    values = {"part_no": "X", "name": "Y"}
    values[field_name] = "   "

    with pytest.raises(ValueError, match=field_name):
        CatalogItem(**values)


def test_catalog_item_rejects_alias_text_instead_of_collection() -> None:
    with pytest.raises(TypeError, match="aliases"):
        CatalogItem("X", "Y", aliases="MCCB")  # type: ignore[arg-type]


def test_catalog_item_is_frozen() -> None:
    item = CatalogItem("X", "Y")

    with pytest.raises(FrozenInstanceError):
        item.name = "Z"  # type: ignore[misc]


def test_catalog_builds_case_insensitive_lookup_indexes() -> None:
    mccb = CatalogItem(
        "ABN103c 100A",
        "Aptomat MCCB 3P 100A",
        aliases=("MCCB 3P 100A",),
    )
    mcb = CatalogItem("MCB-16", "MCB 16A", aliases=("MCB 16A", "Aptomat 16A"))
    catalog = Catalog(
        items=[mccb, mcb],
        source_path="catalog.csv",
        source_sha256="A" * 64,
    )

    assert catalog.item_count == 2
    assert catalog.source_path == Path("catalog.csv")
    assert catalog.source_sha256 == "a" * 64
    assert catalog.get(" abn103c 100A ") is mccb
    assert catalog.get("ABN103C 100A") is mccb
    assert catalog.get("missing") is None
    assert catalog.get("   ") is None
    assert "abn103c 100a" in catalog
    assert "missing" not in catalog
    assert 123 not in catalog
    assert catalog.find_by_alias("mccb 3p 100a") == (mccb,)
    assert catalog.find_by_alias("  MCB 16A  ") == (mcb,)
    assert catalog.find_by_alias("missing") == ()
    assert catalog.find_by_alias("  ") == ()


def test_catalog_find_by_alias_returns_every_match() -> None:
    first = CatalogItem("A", "First", aliases=("Shared",))
    second = CatalogItem("B", "Second", aliases=("shared",))
    catalog = Catalog((first, second), Path("catalog.csv"), "b" * 64)

    assert catalog.find_by_alias("SHARED") == (first, second)


def test_catalog_rejects_duplicate_part_numbers_in_constructor() -> None:
    first = CatalogItem("ABN103c 100A", "First")
    second = CatalogItem("abn103c 100a", "Second")

    with pytest.raises(ValueError, match="duplicate part_no"):
        Catalog((first, second), Path("catalog.csv"), "a" * 64)


@pytest.mark.parametrize("sha256", ["", "abc", "g" * 64, "a" * 63])
def test_catalog_rejects_invalid_source_hash(sha256: str) -> None:
    with pytest.raises(ValueError, match="source_sha256"):
        Catalog((), Path("catalog.csv"), sha256)


def test_catalog_is_frozen() -> None:
    catalog = Catalog((), Path("catalog.csv"), "a" * 64)

    with pytest.raises(FrozenInstanceError):
        catalog.items = ()  # type: ignore[misc]


def test_load_catalog_from_csv_reads_comma_and_normalizes(tmp_path: Path) -> None:
    path = write_csv(tmp_path, COMMA_CSV)

    catalog = load_catalog_from_csv(path)

    assert catalog.item_count == 2
    assert catalog.source_path == path
    assert catalog.source_sha256 == hashlib.sha256(path.read_bytes()).hexdigest()
    mccb = catalog.get("ABN103c 100A")
    assert mccb is not None
    assert mccb.name == "Aptomat MCCB 3P 100A"
    assert mccb.manufacturer == "Hyundai"
    assert mccb.specification == "3P, 100A, 25kA"
    assert mccb.base_unit == "PCS"
    assert mccb.aliases == ("MCCB 3P 100A", "ABN103c")
    assert mccb.category == "MCCB"
    contactor = catalog.get("LC1D25")
    assert contactor is not None
    assert contactor.base_unit == "SET"


def test_load_catalog_from_csv_reads_semicolon_bom_and_vietnamese_headers(
    tmp_path: Path,
) -> None:
    content = (
        "mã hàng;tên thiết bị;hãng;thông số;đơn vị;tên khác;phân loại\n"
        "ABN103c 100A;Aptomat MCCB 3P 100A;Hyundai;3P, 100A;cái;"
        "MCCB 3P 100A;MCCB\n"
    )
    path = write_csv(tmp_path, content, encoding="utf-8-sig")

    catalog = load_catalog_from_csv(path)

    assert catalog.item_count == 1
    item = catalog.get("abn103c 100a")
    assert item is not None
    assert item.name == "Aptomat MCCB 3P 100A"
    assert item.manufacturer == "Hyundai"
    assert item.specification == "3P, 100A"
    assert item.base_unit == "PCS"
    assert item.aliases == ("MCCB 3P 100A",)
    assert item.category == "MCCB"


def test_load_catalog_from_csv_accepts_punctuated_english_headers(
    tmp_path: Path,
) -> None:
    content = (
        "Part No.;Device Name;Manufacturer;Specification;Unit;Aliases;Category\n"
        "ABN103c 100A;Aptomat MCCB 3P 100A;Hyundai;3P, 100A;cái;MCCB 3P 100A;MCCB\n"
    )
    path = write_csv(tmp_path, content)

    catalog = load_catalog_from_csv(path)

    item = catalog.get("ABN103c 100A")
    assert item is not None
    assert item.manufacturer == "Hyundai"
    assert item.category == "MCCB"


def test_load_catalog_from_csv_accepts_unaccented_vietnamese_headers(
    tmp_path: Path,
) -> None:
    content = (
        "ma hang;ten thiet bi;hang;thong so;don vi;ten khac;phan loai\n"
        "ABN103c 100A;Aptomat MCCB 3P 100A;Hyundai;3P, 100A;cái;MCCB 3P 100A;MCCB\n"
    )
    path = write_csv(tmp_path, content)

    catalog = load_catalog_from_csv(path)

    item = catalog.get("ABN103c 100A")
    assert item is not None
    assert item.name == "Aptomat MCCB 3P 100A"
    assert item.base_unit == "PCS"


def test_load_catalog_from_csv_skips_blank_rows_and_defaults_unit(
    tmp_path: Path,
) -> None:
    content = (
        "part_no,name\n"
        "\n"
        "ABN103c 100A,Aptomat MCCB 3P 100A\n"
        "   ,   \n"
        "LC1D25,Contactor 25A\n"
    )
    path = write_csv(tmp_path, content)

    catalog = load_catalog_from_csv(path)

    assert catalog.item_count == 2
    assert catalog.get("ABN103c 100A").base_unit == "PCS"  # type: ignore[union-attr]
    assert catalog.get("LC1D25").aliases == ()  # type: ignore[union-attr]


def test_load_catalog_from_csv_splits_and_deduplicates_aliases(tmp_path: Path) -> None:
    content = (
        "part_no,name,aliases\n"
        'ABN103c 100A,Aptomat MCCB 3P 100A,"MCCB 3P 100A; Aptomat 100A, mccb 3p 100a"\n'
    )
    path = write_csv(tmp_path, content)

    catalog = load_catalog_from_csv(path)

    item = catalog.get("ABN103c 100A")
    assert item is not None
    assert item.aliases == ("MCCB 3P 100A", "Aptomat 100A")


def test_load_catalog_from_csv_reports_duplicate_code_and_rows(tmp_path: Path) -> None:
    content = (
        "part_no,name\n"
        "ABN103c 100A,Aptomat MCCB 3P 100A\n"
        "ABS203c 150A,Aptomat MCCB 3P 150A\n"
        " abn103c 100a ,Aptomat nhập trùng\n"
    )
    path = write_csv(tmp_path, content)

    with pytest.raises(CatalogDuplicateError) as raised:
        load_catalog_from_csv(path)

    error = raised.value
    assert error.code == "DUPLICATE_PART_NO"
    assert error.part_no == "ABN103c 100A"
    assert error.row_numbers == (2, 4)
    assert error.duplicates == (("ABN103c 100A", (2, 4)),)
    assert "ABN103c 100A" in str(error)
    assert "2" in str(error)
    assert "4" in str(error)


def test_load_catalog_from_csv_reports_missing_required_column(tmp_path: Path) -> None:
    path = write_csv(tmp_path, "part_no;manufacturer\nABN103c 100A;Hyundai\n")

    with pytest.raises(CatalogFormatError) as raised:
        load_catalog_from_csv(path)

    error = raised.value
    assert error.code == "MISSING_REQUIRED_COLUMNS"
    assert error.missing_columns == ("name",)
    assert "name" in str(error)
    assert "tên thiết bị" in str(error)


def test_load_catalog_from_csv_reports_all_missing_columns(tmp_path: Path) -> None:
    path = write_csv(tmp_path, "foo,bar\nA,B\n")

    with pytest.raises(CatalogFormatError) as raised:
        load_catalog_from_csv(path)

    assert raised.value.missing_columns == ("part_no", "name")


@pytest.mark.parametrize(
    ("content", "missing_field"),
    [
        ("part_no,name\nABN103c 100A,Aptomat\n,Aptomat thiếu mã\n", "part_no"),
        ("part_no,name\nABN103c 100A,Aptomat\nMCB-16,\n", "name"),
    ],
)
def test_load_catalog_from_csv_reports_row_missing_required_data(
    tmp_path: Path, content: str, missing_field: str
) -> None:
    path = write_csv(tmp_path, content)

    with pytest.raises(CatalogRowError) as raised:
        load_catalog_from_csv(path)

    error = raised.value
    assert error.code == "CATALOG_ROW_ERROR"
    assert error.row_number == 3
    assert error.missing_fields == (missing_field,)
    assert "Dòng 3" in str(error)


def test_load_catalog_from_csv_rejects_empty_file(tmp_path: Path) -> None:
    path = write_csv(tmp_path, "")

    with pytest.raises(CatalogEmptyError) as raised:
        load_catalog_from_csv(path)

    assert raised.value.code == "CATALOG_EMPTY"
    assert "rỗng" in str(raised.value)


def test_load_catalog_from_csv_rejects_header_only_file(tmp_path: Path) -> None:
    path = write_csv(tmp_path, "part_no,name\n")

    with pytest.raises(CatalogEmptyError):
        load_catalog_from_csv(path)


def test_load_catalog_from_csv_rejects_invalid_utf8(tmp_path: Path) -> None:
    path = tmp_path / "invalid.csv"
    path.write_bytes(b"\xff\xfeinvalid\n")

    with pytest.raises(CatalogFormatError, match="UTF-8"):
        load_catalog_from_csv(path)


def test_load_catalog_reports_missing_file(tmp_path: Path) -> None:
    path = tmp_path / "missing.csv"

    with pytest.raises(CatalogFileNotFoundError) as raised:
        load_catalog(path)

    assert raised.value.path == path


def test_load_catalog_rejects_directory_path(tmp_path: Path) -> None:
    with pytest.raises(CatalogFileNotFoundError):
        load_catalog(tmp_path)


def test_load_catalog_rejects_unsupported_extension(tmp_path: Path) -> None:
    path = tmp_path / "catalog.txt"
    path.write_text("part_no,name\nX,Y\n", encoding="utf-8")

    with pytest.raises(CatalogFormatError, match="csv"):
        load_catalog(path)


def test_load_catalog_dispatches_by_extension_case_insensitively(tmp_path: Path) -> None:
    csv_path = write_csv(tmp_path, COMMA_CSV, name="catalog.CSV")
    xlsx_path = make_workbook(
        tmp_path / "catalog.XLSX",
        [
            ("part_no", "name"),
            ("ABN103c 100A", "Aptomat MCCB 3P 100A"),
        ],
    )

    assert load_catalog(csv_path).item_count == 2
    assert load_catalog(xlsx_path).item_count == 1


def test_load_catalog_from_excel_reads_values_and_skips_blank_rows(
    tmp_path: Path,
) -> None:
    path = make_workbook(
        tmp_path / "catalog.xlsx",
        [
            ("mã hàng", "tên thiết bị", "hãng", "thông số", "đơn vị", "tên khác", "phân loại"),
            ("ABN103c 100A", "Aptomat MCCB 3P 100A", "Hyundai", "3P, 100A", "cái", "MCCB 3P 100A", "MCCB"),
            (),
            ("LC1D25", "Contactor 25A", "Schneider", "3P 25A", "bộ", "Contactor 25A", "Contactor"),
        ],
    )

    catalog = load_catalog_from_excel(path)

    assert catalog.item_count == 2
    mccb = catalog.get("ABN103c 100A")
    assert mccb is not None
    assert mccb.manufacturer == "Hyundai"
    assert mccb.base_unit == "PCS"
    assert mccb.aliases == ("MCCB 3P 100A",)
    contactor = catalog.get("LC1D25")
    assert contactor is not None
    assert contactor.base_unit == "SET"


def test_load_catalog_from_excel_normalizes_numeric_cells(tmp_path: Path) -> None:
    path = make_workbook(
        tmp_path / "numeric.xlsx",
        [
            ("part_no", "name", "base_unit"),
            (12345, "Numeric part", "ea"),
            (67890.0, "Float part", ""),
        ],
    )

    catalog = load_catalog_from_excel(path)

    assert catalog.item_count == 2
    item = catalog.get("12345")
    assert item is not None
    assert item.base_unit == "PCS"
    float_item = catalog.get("67890")
    assert float_item is not None
    assert float_item.name == "Float part"


def test_load_catalog_from_excel_rejects_empty_workbook(tmp_path: Path) -> None:
    path = make_workbook(tmp_path / "empty.xlsx", [])

    with pytest.raises(CatalogEmptyError):
        load_catalog_from_excel(path)


def test_load_catalog_from_excel_rejects_header_only_workbook(tmp_path: Path) -> None:
    path = make_workbook(tmp_path / "header.xlsx", [("part_no", "name")])

    with pytest.raises(CatalogEmptyError):
        load_catalog_from_excel(path)


def test_load_catalog_from_excel_rejects_missing_columns(tmp_path: Path) -> None:
    path = make_workbook(
        tmp_path / "missing.xlsx",
        [("part_no", "manufacturer"), ("ABN103c 100A", "Hyundai")],
    )

    with pytest.raises(CatalogFormatError) as raised:
        load_catalog_from_excel(path)

    assert raised.value.missing_columns == ("name",)


def test_load_catalog_from_excel_rejects_corrupt_workbook(tmp_path: Path) -> None:
    path = tmp_path / "corrupt.xlsx"
    path.write_bytes(b"not an Excel workbook\n")

    with pytest.raises(CatalogFormatError, match="Excel"):
        load_catalog_from_excel(path)


def test_load_catalog_from_excel_reports_duplicate_rows(tmp_path: Path) -> None:
    path = make_workbook(
        tmp_path / "duplicate.xlsx",
        [
            ("part_no", "name"),
            ("ABN103c 100A", "First"),
            ("ABS203c 150A", "Second"),
            ("abn103c 100a", "Third"),
        ],
    )

    with pytest.raises(CatalogDuplicateError) as raised:
        load_catalog_from_excel(path)

    assert raised.value.row_numbers == (2, 4)


@pytest.mark.parametrize("loader", [load_catalog, load_catalog_from_csv, load_catalog_from_excel])
def test_loaders_reject_non_path_input(loader) -> None:
    with pytest.raises(TypeError, match="path"):
        loader(123)  # type: ignore[arg-type]


def test_catalog_io_has_no_qt_dependency() -> None:
    source = Path(catalog_io.__file__).read_text(encoding="utf-8")

    assert "PySide6" not in source
    assert "panelbom.ui" not in source


def test_catalog_api_is_exported_from_core_package() -> None:
    from panelbom.core import Catalog as ExportedCatalog
    from panelbom.core import load_catalog as exported_loader

    assert ExportedCatalog is Catalog
    assert exported_loader is load_catalog
