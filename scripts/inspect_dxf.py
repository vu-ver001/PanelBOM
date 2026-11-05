"""Print a source inventory without modifying the drawing or inferring devices."""

import argparse
import json
import sys
from collections import Counter

from panelbom.core.dxf_reader import SUPPORTED_SCOPE, DxfReadError, read_dxf
from panelbom.core.models import SourceRole
from panelbom.core.read_support import READER_CAPABILITIES, READER_SCOPE_ID
from panelbom.core.region_filter import PanelRegion, Rectangle, select_region


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("drawing", help="Path to an ASCII DXF file")
    parser.add_argument("--bounds", nargs=4, type=float,
                        metavar=("XMIN", "YMIN", "XMAX", "YMAX"))
    parser.add_argument("--panel-id", help="Declared panel name for the selected region")
    parser.add_argument("--region-id", help="Region identifier; defaults to selected")
    parser.add_argument("--role", choices=[role.value for role in SourceRole])
    parser.add_argument("--layer", action="append", dest="layers",
                        help="Exact layer name; repeat to include multiple layers")
    arguments = parser.parse_args()
    bounds = None
    if arguments.bounds is None:
        if any(v is not None for v in (
            arguments.panel_id, arguments.region_id, arguments.role, arguments.layers
        )):
            parser.error("Selection options require --bounds and --panel-id.")
    else:
        if not arguments.panel_id or not arguments.panel_id.strip():
            parser.error("--bounds requires a nonblank --panel-id.")
        try:
            bounds = Rectangle(*arguments.bounds)
        except ValueError as error:
            parser.error(str(error))
    try:
        result = read_dxf(arguments.drawing)
    except DxfReadError as error:
        print(str(error), file=sys.stderr)
        return 1
    selection_summary = None
    if bounds is not None:
        try:
            region = PanelRegion(
                region_id=arguments.region_id if arguments.region_id is not None else "selected",
                panel_id=arguments.panel_id, drawing=result.drawing, bounds=bounds,
                role=SourceRole(arguments.role or SourceRole.PRIMARY), layers=arguments.layers,
            )
            selection = select_region(result, region)
        except (TypeError, ValueError) as error:
            parser.error(str(error))
        selection_summary = {
            "region_id": region.region_id, "panel_id": region.panel_id, "role": region.role,
            "bounds": [bounds.xmin, bounds.ymin, bounds.xmax, bounds.ymax],
            "layers": region.layers, "source_count": len(selection.sources),
            "source_counts": dict(Counter(s.entity_type for s in selection.sources)),
        }
    print(json.dumps({
        "drawing": result.drawing.name,
        "sha256": result.drawing.sha256,
        "dxf_version": result.dxf_version,
        "units_code": result.units_code,
        "scope": SUPPORTED_SCOPE,
        "support": {
            "scope_id": READER_SCOPE_ID, "status": result.support.status,
            "blocking_issue_count": len(result.issues),
            "issue_counts": dict(result.support.issue_counts),
            "capabilities": [
                {"feature": c.feature, "level": c.level, "description": c.description}
                for c in READER_CAPABILITIES
            ],
        },
        "source_count": len(result.sources),
        "source_counts": dict(Counter(source.entity_type for source in result.sources)),
        "modelspace_counts": dict(result.modelspace_counts),
        "ignored_counts": dict(result.ignored_counts),
        "selection": selection_summary,
        "issues": [{"code": i.code, "message": i.message, "handle": i.handle, "action": i.action}
                   for i in result.issues],
    }, ensure_ascii=False, indent=2))
    return 2 if result.has_issues else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
