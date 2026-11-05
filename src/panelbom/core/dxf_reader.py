"""Read top-level CAD evidence from an immutable snapshot of an ASCII DXF file."""

import hashlib
import io
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import ezdxf
from ezdxf.entities import DXFGraphic, Insert
from ezdxf.filemanagement import dxf_stream_info

from panelbom.core.models import (
    CadEntityType,
    DrawingRevision,
    RawAttribute,
    SourceReference,
)
from panelbom.core.read_support import ImportAssessment, ReadIssue

SUPPORTED_SCOPE = "Modelspace: top-level INSERT/ATTRIB, TEXT, MTEXT; no block expansion"
_SOURCE_TYPES = {"INSERT", "TEXT", "MTEXT"}
_GEOMETRY_TYPES = {
    "LINE", "LWPOLYLINE", "POLYLINE", "VERTEX", "SEQEND", "CIRCLE", "ARC",
    "ELLIPSE", "SPLINE", "HATCH", "SOLID", "TRACE", "3DFACE", "POINT",
}


class DxfReadError(Exception):
    """The file cannot be read as an input supported by this reader."""


@dataclass(frozen=True)
class DxfReadResult:
    drawing: DrawingRevision
    dxf_version: str
    units_code: int
    sources: tuple[SourceReference, ...]
    modelspace_counts: tuple[tuple[str, int], ...]
    issues: tuple[ReadIssue, ...]

    @property
    def has_issues(self) -> bool:
        return bool(self.issues)

    @property
    def support(self) -> ImportAssessment:
        return ImportAssessment(self.issues)

    @property
    def ignored_counts(self) -> tuple[tuple[str, int], ...]:
        """All Modelspace entity types not extracted as source records."""
        return tuple((kind, count) for kind, count in self.modelspace_counts
                     if kind not in _SOURCE_TYPES)


def _reference(entity: DXFGraphic, drawing: DrawingRevision) -> SourceReference:
    kind = entity.dxftype()
    # TEXT and INSERT anchors are in OCS; MTEXT insertion is already WCS.
    position = entity.dxf.insert if kind == "MTEXT" else entity.ocs().to_wcs(entity.dxf.insert)
    return SourceReference(
        drawing=drawing, handle=entity.dxf.handle, entity_type=CadEntityType(kind),
        layer=entity.dxf.layer, position=tuple(position),
        raw_text=entity.text if kind == "MTEXT" else (entity.dxf.text if kind == "TEXT" else ""),
        attributes=tuple(RawAttribute(a.dxf.tag, a.dxf.text) for a in entity.attribs)
        if kind == "INSERT" else (),
        block_name=entity.dxf.name if kind == "INSERT" else None,
    )


def read_dxf(path: str | Path) -> DxfReadResult:
    """Read evidence, never infer devices, quantities, or review approval.

    Errors at file level raise DxfReadError. Unsupported/invalid occurrences
    remain explicit issues beside any source records that could be extracted.
    """
    path = Path(path)
    if path.suffix.lower() != ".dxf":
        raise DxfReadError("Expected a DXF file; export DWG to DXF before importing.")
    try:
        snapshot = path.read_bytes()
    except OSError as error:
        raise DxfReadError(f"Cannot open DXF file: {path.name}") from error
    if snapshot.startswith(b"AutoCAD Binary DXF"):
        raise DxfReadError("Binary DXF is not supported; export an ASCII DXF file.")
    # A truncated DXF may otherwise be partially accepted by a tolerant parser.
    if [line.strip() for line in snapshot[-128:].strip().splitlines()][-2:] != [b"0", b"EOF"]:
        raise DxfReadError("Invalid or truncated DXF: missing final 0/EOF marker.")
    try:
        # Latin-1 is only a lossless byte view for scanning the ASCII header.
        # Decode the actual snapshot strictly with the declared DXF encoding.
        with io.TextIOWrapper(io.BytesIO(snapshot), encoding="latin-1") as header:
            info = dxf_stream_info(header)
        with io.TextIOWrapper(
            io.BytesIO(snapshot), encoding=info.encoding, errors="strict", newline=None
        ) as stream:
            document = ezdxf.read(stream)
        if document.dxfversion != info.version:
            raise ValueError("Parsed DXF version differs from the source header")
    except (ezdxf.DXFError, UnicodeError, ValueError, LookupError) as error:
        raise DxfReadError("Invalid DXF structure or text encoding; check the exported file.") from error

    drawing = DrawingRevision(path.name, hashlib.sha256(snapshot).hexdigest())
    modelspace = document.modelspace()
    counts = Counter(entity.dxftype() for entity in modelspace)
    sources = []
    issues = []
    source_keys = set()
    block_features = {}
    for entity in modelspace:
        kind = entity.dxftype()
        if kind not in _SOURCE_TYPES:
            if kind not in _GEOMETRY_TYPES:
                issues.append(ReadIssue(
                    "unsupported_entity", f"Modelspace {kind} is not extracted.",
                    entity.dxf.get("handle"),
                ))
            continue
        if isinstance(entity, Insert):
            name = entity.dxf.name
            if name not in block_features:
                block = document.blocks.get(name)
                features = []
                if block is None:
                    features.append(("missing_block", f"Block definition {name} is missing."))
                else:
                    if block.block.is_xref or block.block.is_xref_overlay:
                        features.append(("xref_not_read", f"Xref {name} is not expanded."))
                    skipped = {child.dxftype() for child in block
                               if child.dxftype() not in _GEOMETRY_TYPES | {"ATTDEF"}}
                    if "INSERT" in skipped:
                        features.append((
                            "nested_insert_not_expanded", f"Block {name} contains nested INSERT.",
                        ))
                        skipped.remove("INSERT")
                    if skipped:
                        features.append((
                            "block_content_not_read",
                            f"Block {name} contains unexpanded source types: {', '.join(sorted(skipped))}.",
                        ))
                block_features[name] = features
            issues.extend(ReadIssue(code, message, entity.dxf.handle)
                          for code, message in block_features[name])
            if entity.dxf.row_count > 1 or entity.dxf.column_count > 1:
                issues.append(ReadIssue(
                    "minsert_not_expanded", "Array INSERT is retained as one source, not a count.",
                    entity.dxf.handle,
                ))
            if any(a.has_embedded_mtext_entity for a in entity.attribs):
                issues.append(ReadIssue(
                    "attribute_mtext_not_read", "Embedded attribute MTEXT is not extracted.",
                    entity.dxf.handle,
                ))
        try:
            source = _reference(entity, drawing)
            if source.source_key in source_keys:
                raise ValueError("Duplicate source identity")
        except (ezdxf.DXFError, ValueError, TypeError, OverflowError) as error:
            issues.append(ReadIssue(
                "invalid_source", f"Cannot extract {kind}: {error}", entity.dxf.get("handle"),
            ))
            continue
        source_keys.add(source.source_key)
        sources.append(source)

    for layout in document.layouts:
        if layout.name != "Model" and len(layout):
            issues.append(ReadIssue(
                "paperspace_not_read", f"Layout {layout.name} contains data not extracted."
            ))
    return DxfReadResult(
        drawing=drawing, dxf_version=document.dxfversion,
        units_code=document.header.get("$INSUNITS", 0), sources=tuple(sources),
        modelspace_counts=tuple(sorted(counts.items())), issues=tuple(issues),
    )
