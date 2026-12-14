"""Load, validate and normalize the material catalog from CSV or Excel."""

import csv
import hashlib
import io
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time
from math import isfinite
from pathlib import Path
from types import MappingProxyType
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

_REQUIRED_FIELDS = ("part_no", "name")
_FIELD_LABELS = {
    "part_no": "mã hàng",
    "name": "tên thiết bị",
}
_HEADER_ALIASES = {
    "part_no": (
        "part_no",
        "part no",
        "part number",
        "partnumber",
        "product_code",
        "product code",
        "item_code",
        "item code",
        "mã hàng",
        "mã hàng hóa",
        "mã hàng hoá",
        "mã vật tư",
        "mã sản phẩm",
        "mã thiết bị",
        "mã linh kiện",
        "mã vt",
    ),
    "name": (
        "name",
        "device name",
        "description",
        "tên",
        "tên thiết bị",
        "tên tb",
        "tên vật tư",
        "tên hàng",
        "tên hàng hóa",
        "tên hàng hoá",
        "tên linh kiện",
        "mô tả",
    ),
    "manufacturer": (
        "manufacturer",
        "brand",
        "maker",
        "vendor",
        "hãng",
        "hãng sản xuất",
        "hãng sx",
        "hãng chế tạo",
        "nhà sản xuất",
        "nhà chế tạo",
    ),
    "specification": (
        "specification",
        "spec",
        "specs",
        "thông số",
        "thông số kỹ thuật",
        "thông số kt",
        "quy cách",
        "quy cách kỹ thuật",
    ),
    "base_unit": (
        "base_unit",
        "base unit",
        "unit",
        "units",
        "unit of measure",
        "uom",
        "đơn vị",
        "đơn vị tính",
        "đơn vị cơ sở",
        "đvt",
        "đv",
    ),
    "aliases": (
        "aliases",
        "alias",
        "tên khác",
        "tên gọi khác",
        "tên thay thế",
        "tên viết tắt",
        "bí danh",
        "ký hiệu",
        "ký hiệu cad",
    ),
    "category": (
        "category",
        "type",
        "device family",
        "nhóm",
        "nhóm vật tư",
        "nhóm vt",
        "nhóm thiết bị",
        "phân loại",
        "loại",
        "loại thiết bị",
    ),
}
_UNIT_ALIASES = {
    "pcs": "PCS",
    "pc": "PCS",
    "piece": "PCS",
    "pieces": "PCS",
    "each": "PCS",
    "cái": "PCS",
    "cai": "PCS",
    "chiếc": "PCS",
    "chiec": "PCS",
    "c/c": "PCS",
    "ea": "PCS",
    "set": "SET",
    "bộ": "SET",
    "bo": "SET",
    "m": "M",
    "mét": "M",
    "met": "M",
    "meter": "M",
    "metre": "M",
}


class CatalogError(Exception):
    """Base class for catalog loading and validation failures."""

    code = "CATALOG_ERROR"


class CatalogFileNotFoundError(CatalogError):
    """The requested catalog path does not exist or is not a regular file."""

    code = "CATALOG_FILE_NOT_FOUND"

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        super().__init__(
            f"Không tìm thấy tệp danh mục hoặc đường dẫn không phải tệp: {self.path}"
        )


class CatalogFormatError(CatalogError):
    """The catalog structure, encoding or extension is not supported."""

    code = "CATALOG_FORMAT_ERROR"

    def __init__(
        self,
        message: str,
        *,
        missing_columns: Sequence[str] = (),
        path: str | Path | None = None,
    ) -> None:
        self.missing_columns = tuple(missing_columns)
        if self.missing_columns:
            self.code = "MISSING_REQUIRED_COLUMNS"
        self.path = Path(path) if path is not None else None
        super().__init__(message)


class CatalogDuplicateError(CatalogError):
    """Duplicate part numbers were found; reported row numbers are 1-indexed."""

    code = "DUPLICATE_PART_NO"

    def __init__(
        self,
        duplicates: Mapping[str, Iterable[int]]
        | Iterable[tuple[str, Iterable[int]]]
        | str,
        rows: Iterable[int] | None = None,
        *,
        path: str | Path | None = None,
    ) -> None:
        if rows is not None:
            duplicates = {str(duplicates): rows}
        elif isinstance(duplicates, str):
            raise ValueError("duplicates must map part numbers to row numbers")
        if isinstance(duplicates, Mapping):
            pairs = tuple(duplicates.items())
        else:
            pairs = tuple(duplicates)
        normalized = tuple(
            (str(part_no), tuple(sorted({int(row) for row in row_numbers})))
            for part_no, row_numbers in pairs
        )
        if not normalized or any(not row_numbers for _, row_numbers in normalized):
            raise ValueError("duplicates must contain at least one part number with rows")
        self.duplicates = normalized
        self.duplicate_map = dict(normalized)
        self.part_no = normalized[0][0] if len(normalized) == 1 else None
        self.row_numbers = normalized[0][1] if len(normalized) == 1 else ()
        self.rows = self.row_numbers
        self.path = Path(path) if path is not None else None
        details = "; ".join(
            f"'{part_no}' ở dòng {', '.join(str(row) for row in row_numbers)}"
            for part_no, row_numbers in normalized
        )
        location = f" trong {self.path}" if self.path is not None else ""
        super().__init__(f"Mã hàng bị trùng{location}: {details}")


class CatalogRowError(CatalogError):
    """A data row is present but a required field is blank."""

    code = "CATALOG_ROW_ERROR"

    def __init__(
        self,
        row_number: int,
        missing_fields: Sequence[str] = (),
        *,
        path: str | Path | None = None,
    ) -> None:
        self.row_number = row_number
        self.line_number = row_number
        self.row = row_number
        self.missing_fields = tuple(missing_fields)
        self.missing_field = (
            self.missing_fields[0] if len(self.missing_fields) == 1 else None
        )
        self.path = Path(path) if path is not None else None
        location = f" trong {self.path}" if self.path is not None else ""
        if self.missing_fields:
            labels = ", ".join(
                f"{name} ({_FIELD_LABELS.get(name, name)})" for name in self.missing_fields
            )
            message = f"Dòng {row_number}{location} thiếu dữ liệu bắt buộc: {labels}"
        else:
            message = f"Dòng {row_number}{location} thiếu dữ liệu bắt buộc"
        super().__init__(message)


class CatalogEmptyError(CatalogError):
    """The catalog has no header or no data rows."""

    code = "CATALOG_EMPTY"

    def __init__(
        self,
        path: str | Path | None = None,
        message: str | None = None,
    ) -> None:
        self.path = Path(path) if path is not None else None
        detail = f": {self.path}" if self.path is not None else ""
        super().__init__(
            message or f"Tệp danh mục rỗng hoặc không có dòng dữ liệu{detail}"
        )


def _match_key(value: str) -> str:
    """Fold a lookup value without changing its meaningful punctuation."""
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


def _header_key(value: str) -> str:
    """Fold a header so English, Vietnamese and unaccented spellings all match."""
    folded = _match_key(value)
    decomposed = unicodedata.normalize("NFD", folded)
    without_marks = "".join(
        character for character in decomposed if unicodedata.category(character) != "Mn"
    )
    ascii_like = without_marks.replace("đ", "d")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", ascii_like).split())


_HEADER_LOOKUP = {
    _header_key(alias): canonical
    for canonical, aliases in _HEADER_ALIASES.items()
    for alias in aliases
}


def normalize_unit(value: str) -> str:
    """Chuẩn hóa đơn vị về mã base_unit thống nhất (PCS, SET, M, ...).

    Tái chọn lại bảng quy đổi đơn vị có sẵn trong catalog; không sao chép
    bảng này sang module khác.
    """
    if not isinstance(value, str):
        raise TypeError("base_unit must be text")
    key = _match_key(value)
    if not key:
        return "PCS"
    return _UNIT_ALIASES.get(key, key.upper())


# Giữ tên private để các đoạn mã nội bộ đã gọi _normalize_unit vẫn hoạt động.
_normalize_unit = normalize_unit


def _parse_aliases(value: str) -> tuple[str, ...]:
    aliases: list[str] = []
    seen: set[str] = set()
    for part in value.replace(";", ",").split(","):
        alias = part.strip()
        if not alias:
            continue
        key = _match_key(alias)
        if key in seen:
            continue
        seen.add(key)
        aliases.append(alias)
    return tuple(aliases)


def _require_text(value: str, field_name: str, *, required: bool = False) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be text")
    text = value.strip()
    if required and not text:
        raise ValueError(f"{field_name} must not be blank")
    return text


@dataclass(frozen=True)
class CatalogItem:
    """One normalized material entry from the master catalog."""

    part_no: str
    name: str
    manufacturer: str = ""
    specification: str = ""
    base_unit: str = "PCS"
    aliases: tuple[str, ...] = ()
    category: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "part_no", _require_text(self.part_no, "part_no", required=True)
        )
        object.__setattr__(self, "name", _require_text(self.name, "name", required=True))
        object.__setattr__(
            self, "manufacturer", _require_text(self.manufacturer, "manufacturer")
        )
        object.__setattr__(
            self, "specification", _require_text(self.specification, "specification")
        )
        object.__setattr__(self, "base_unit", normalize_unit(self.base_unit))
        object.__setattr__(self, "category", _require_text(self.category, "category"))
        if isinstance(self.aliases, str):
            raise TypeError("aliases must be a collection of text, not a single string")
        normalized_aliases: list[str] = []
        seen_aliases: set[str] = set()
        for alias in self.aliases:
            text = _require_text(alias, "alias", required=True)
            key = _match_key(text)
            if key in seen_aliases:
                continue
            seen_aliases.add(key)
            normalized_aliases.append(text)
        object.__setattr__(self, "aliases", tuple(normalized_aliases))


@dataclass(frozen=True)
class Catalog:
    """An immutable catalog with case-insensitive part number and alias lookups."""

    items: tuple[CatalogItem, ...]
    source_path: Path
    source_sha256: str
    _by_part_no: Mapping[str, CatalogItem] = field(
        init=False, repr=False, compare=False
    )
    _by_alias: Mapping[str, tuple[CatalogItem, ...]] = field(
        init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        items = tuple(self.items)
        if any(not isinstance(item, CatalogItem) for item in items):
            raise TypeError("items must contain CatalogItem objects")
        object.__setattr__(self, "items", items)
        if not isinstance(self.source_path, (str, Path)):
            raise TypeError("source_path must be a path or text")
        object.__setattr__(self, "source_path", Path(self.source_path))
        sha256 = self.source_sha256
        if not isinstance(sha256, str) or re.fullmatch(r"[0-9A-Fa-f]{64}", sha256) is None:
            raise ValueError("source_sha256 must contain exactly 64 hexadecimal characters")
        object.__setattr__(self, "source_sha256", sha256.lower())

        by_part_no: dict[str, CatalogItem] = {}
        by_alias: dict[str, list[CatalogItem]] = {}
        for item in items:
            key = _match_key(item.part_no)
            if key in by_part_no:
                raise ValueError(f"Catalog contains duplicate part_no: {item.part_no}")
            by_part_no[key] = item
            for alias in item.aliases:
                by_alias.setdefault(_match_key(alias), []).append(item)
        object.__setattr__(self, "_by_part_no", MappingProxyType(by_part_no))
        object.__setattr__(
            self,
            "_by_alias",
            MappingProxyType({key: tuple(value) for key, value in by_alias.items()}),
        )

    @property
    def item_count(self) -> int:
        return len(self.items)

    def get(self, part_no: str) -> CatalogItem | None:
        """Return the item whose part number matches case-insensitively."""
        if not isinstance(part_no, str):
            raise TypeError("part_no must be text")
        key = _match_key(part_no)
        if not key:
            return None
        return self._by_part_no.get(key)

    def find_by_alias(self, alias: str) -> tuple[CatalogItem, ...]:
        """Return every item that declares the given alias, ignoring case."""
        if not isinstance(alias, str):
            raise TypeError("alias must be text")
        key = _match_key(alias)
        if not key:
            return ()
        return self._by_alias.get(key, ())

    def __contains__(self, part_no: object) -> bool:
        if not isinstance(part_no, str):
            return False
        return self.get(part_no) is not None


def _existing_file(path: str | Path) -> Path:
    if not isinstance(path, (str, Path)):
        raise TypeError("path must be a path or text")
    source = Path(path)
    if not source.exists() or not source.is_file():
        raise CatalogFileNotFoundError(source)
    return source


def _read_bytes(source: Path) -> bytes:
    try:
        return source.read_bytes()
    except OSError as error:
        raise CatalogError(f"Không đọc được tệp danh mục {source}: {error}") from error


def _detect_delimiter(text: str) -> str:
    sample = text[:8192]
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;").delimiter
    except csv.Error:
        first_line = next((line for line in sample.splitlines() if line.strip()), "")
        return ";" if first_line.count(";") > first_line.count(",") else ","


def _csv_rows(text: str, source: Path) -> Iterable[tuple[int, tuple[object, ...]]]:
    if not text.strip():
        raise CatalogEmptyError(source)
    delimiter = _detect_delimiter(text)
    try:
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
        for row in reader:
            yield reader.line_num, tuple(row)
    except csv.Error as error:
        raise CatalogFormatError(
            f"Không đọc được tệp CSV {source}: {error}", path=source
        ) from error


def _cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float):
        if not isfinite(value):
            return str(value)
        if value.is_integer():
            return str(int(value))
        return format(value, ".15g")
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    return str(value).strip()


def _excel_rows(
    source: Path, data: bytes
) -> tuple[tuple[int, tuple[object, ...]], ...]:
    stream = io.BytesIO(data)
    try:
        try:
            workbook = load_workbook(stream, read_only=True, data_only=True)
        except (
            InvalidFileException,
            BadZipFile,
            OSError,
            ValueError,
            KeyError,
            SyntaxError,
        ) as error:
            raise CatalogFormatError(
                f"Không đọc được tệp Excel {source}: {error}", path=source
            ) from error
        try:
            sheet = workbook.active
            if sheet is None:
                raise CatalogEmptyError(source)
            rows = tuple(
                (row_number, tuple(values))
                for row_number, values in enumerate(
                    sheet.iter_rows(values_only=True), start=1
                )
            )
        finally:
            workbook.close()
    finally:
        stream.close()
    return rows


def _column_map(header: Sequence[str]) -> dict[str, int]:
    columns: dict[str, int] = {}
    for index, value in enumerate(header):
        canonical = _HEADER_LOOKUP.get(_header_key(value))
        if canonical is not None and canonical not in columns:
            columns[canonical] = index
    return columns


def _field(values: Sequence[str], columns: Mapping[str, int], name: str) -> str:
    index = columns.get(name)
    if index is None or index >= len(values):
        return ""
    return values[index]


def _build_catalog(
    source: Path,
    rows: Iterable[tuple[int, Sequence[object]]],
    data: bytes,
) -> Catalog:
    header: tuple[str, ...] | None = None
    data_rows: list[tuple[int, tuple[str, ...]]] = []
    for row_number, raw_values in rows:
        values = tuple(_cell_text(value) for value in raw_values)
        if not any(values):
            continue
        if header is None:
            header = values
        else:
            data_rows.append((row_number, values))

    if header is None:
        raise CatalogEmptyError(source)

    columns = _column_map(header)
    missing_columns = tuple(
        name for name in _REQUIRED_FIELDS if name not in columns
    )
    if missing_columns:
        labels = ", ".join(
            f"{name} ({_FIELD_LABELS[name]})" for name in missing_columns
        )
        raise CatalogFormatError(
            f"Tệp danh mục {source} thiếu cột bắt buộc: {labels}",
            missing_columns=missing_columns,
            path=source,
        )
    if not data_rows:
        raise CatalogEmptyError(source)

    items: list[CatalogItem] = []
    seen_part_numbers: dict[str, tuple[str, list[int]]] = {}
    for row_number, values in data_rows:
        part_no = _field(values, columns, "part_no")
        name = _field(values, columns, "name")
        missing_fields = tuple(
            field_name
            for field_name, field_value in (("part_no", part_no), ("name", name))
            if not field_value
        )
        if missing_fields:
            raise CatalogRowError(row_number, missing_fields, path=source)

        key = _match_key(part_no)
        if key in seen_part_numbers:
            seen_part_numbers[key][1].append(row_number)
        else:
            seen_part_numbers[key] = (part_no, [row_number])

        items.append(
            CatalogItem(
                part_no=part_no,
                name=name,
                manufacturer=_field(values, columns, "manufacturer"),
                specification=_field(values, columns, "specification"),
                base_unit=_field(values, columns, "base_unit"),
                aliases=_parse_aliases(_field(values, columns, "aliases")),
                category=_field(values, columns, "category"),
            )
        )

    duplicates = {
        part_no: row_numbers
        for part_no, row_numbers in seen_part_numbers.values()
        if len(row_numbers) > 1
    }
    if duplicates:
        raise CatalogDuplicateError(duplicates, path=source)

    return Catalog(
        items=tuple(items),
        source_path=source,
        source_sha256=hashlib.sha256(data).hexdigest(),
    )


def load_catalog_from_csv(path: str | Path) -> Catalog:
    """Read a UTF-8 CSV catalog with comma or semicolon delimiters."""
    source = _existing_file(path)
    data = _read_bytes(source)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise CatalogFormatError(
            f"Tệp CSV {source} phải dùng mã hóa UTF-8: {error}", path=source
        ) from error
    return _build_catalog(source, _csv_rows(text, source), data)


def load_catalog_from_excel(path: str | Path) -> Catalog:
    """Read an ``.xlsx`` catalog using openpyxl in read-only mode."""
    source = _existing_file(path)
    data = _read_bytes(source)
    return _build_catalog(source, _excel_rows(source, data), data)


def load_catalog(path: str | Path) -> Catalog:
    """Read a catalog, choosing CSV or Excel from the file extension."""
    source = _existing_file(path)
    suffix = source.suffix.lower()
    if suffix == ".csv":
        return load_catalog_from_csv(source)
    if suffix == ".xlsx":
        return load_catalog_from_excel(source)
    supported = suffix if suffix else "(không có phần mở rộng)"
    raise CatalogFormatError(
        f"Định dạng danh mục không được hỗ trợ: {supported}. Chỉ hỗ trợ .csv và .xlsx."
    )


__all__ = [
    "Catalog",
    "CatalogDuplicateError",
    "CatalogEmptyError",
    "CatalogError",
    "CatalogFileNotFoundError",
    "CatalogFormatError",
    "CatalogItem",
    "CatalogRowError",
    "load_catalog",
    "load_catalog_from_csv",
    "load_catalog_from_excel",
    "normalize_unit",
]
