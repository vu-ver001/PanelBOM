"""Generate the C3.4 synthetic CAD fixture without reading any company files.

The drawing contains only geometric block definitions (LINE/LWPOLYLINE/CIRCLE)
so ``read_dxf()`` reports no known blockers, plus anonymous blocks
(``*U...``/``A$C...``), a strange block, formatted MTEXT, cabinet title texts
that contain device-like keywords, unit symbols and real device information
texts. All names and codes are artificial labels for testing only.
"""

import argparse
from pathlib import Path

import ezdxf

DRAWING_NAME = "synthetic_geometric_panel_v1.dxf"


def _add_geometric_block(document, name, rect, circle_radius=None):
    """Create a block definition holding only basic CAD geometry."""
    block = document.blocks.new(name)
    (min_x, min_y), (max_x, max_y) = rect
    block.add_lwpolyline(
        [(min_x, min_y), (max_x, min_y), (max_x, max_y), (min_x, max_y)],
        close=True,
    )
    if circle_radius is not None:
        cx = (min_x + max_x) / 2
        cy = (min_y + max_y) / 2
        block.add_circle((cx, cy), circle_radius)
    return block


def create_sample(output: Path) -> None:
    """Write a new DXF file; refuse to overwrite an existing file."""
    document = ezdxf.new("R2018")
    document.header["$LASTSAVEDBY"] = "PanelBOM C3.4 synthetic generator"
    for name in ("PANEL_PRIMARY", "PANEL_NOTES"):
        document.layers.new(name)

    # --- Block definitions: basic geometry only, no ATTRIB inside ----------
    geometric_blocks = [
        ("DEN PHA DO", ((-12, -12), (12, 12)), 9),
        ("DEN PHA VANG", ((-12, -12), (12, 12)), 9),
        ("DEN PHA XANH", ((-12, -12), (12, 12)), 9),
        ("FUSE-FRONT-TAIWAN", ((-14, -10), (14, 10)), None),
        ("MS722", ((-10, -10), (10, 10)), None),
        ("BAN LE HL 012 B", ((-14, -6), (14, 6)), None),
        ("HL011-D", ((-14, -6), (14, 6)), None),
        ("PHIP-KEP-4PHASE-SIDE", ((-16, -10), (16, 10)), None),
        ("*U10", ((-8, -8), (8, 8)), None),
        ("A$C123456", ((-8, -8), (8, 8)), None),
        ("XYZ_UNKNOWN_BLOCK", ((-10, -10), (10, 10)), None),
        ("DEMO_DEVICE", ((-30, -20), (30, 20)), None),
    ]
    for name, rect, radius in geometric_blocks:
        _add_geometric_block(document, name, rect, radius)

    # ATTDEF belongs to the supported source types; the full template keeps
    # the C2.1 path exercised when a RecognitionProfile is also supplied.
    demo_device = document.blocks.get("DEMO_DEVICE")
    for index, tag in enumerate(("TAG", "DEVICE", "POLES", "RATING", "CODE", "UNIT")):
        demo_device.add_attdef(tag, insert=(0, -30 - 2 * index), height=1)

    modelspace = document.modelspace()

    # --- Inserts of geometric blocks on the primary panel layer ------------
    inserts = [
        ("PANEL_PRIMARY", (10, 60, 0), "DEN PHA DO"),
        ("PANEL_PRIMARY", (32, 60, 0), "DEN PHA VANG"),
        ("PANEL_PRIMARY", (54, 60, 0), "DEN PHA XANH"),
        ("PANEL_PRIMARY", (76, 60, 0), "FUSE-FRONT-TAIWAN"),
        ("PANEL_PRIMARY", (98, 60, 0), "MS722"),
        ("PANEL_PRIMARY", (10, 30, 0), "BAN LE HL 012 B"),
        ("PANEL_PRIMARY", (34, 30, 0), "HL011-D"),
        ("PANEL_PRIMARY", (58, 30, 0), "PHIP-KEP-4PHASE-SIDE"),
        ("PANEL_PRIMARY", (82, 30, 0), "*U10"),
        ("PANEL_PRIMARY", (106, 30, 0), "A$C123456"),
        ("PANEL_PRIMARY", (10, 10, 0), "XYZ_UNKNOWN_BLOCK"),
        ("PANEL_PRIMARY", (130, 60, 0), "DEMO_DEVICE"),
    ]
    for layer, point, block_name in inserts:
        reference = modelspace.add_blockref(block_name, point, dxfattribs={"layer": layer})
        if block_name == "DEMO_DEVICE":
            # INSERT đủ sáu ATTRIB chuẩn: đường dẫn C2.1 vẫn được pratiquen khi có profile.
            reference.add_auto_attribs(
                {
                    "TAG": "Q9",
                    "DEVICE": "MCCB",
                    "POLES": "3P",
                    "RATING": "100A",
                    "CODE": "DEMO-MCCB-100",
                    "UNIT": "cái",
                }
            )

    # --- Free texts on the notes layer -------------------------------------
    # Title/noise texts containing device-like keywords: must stay DESCRIPTION.
    notes_texts = [
        ("PANEL_NOTES", (10, 95, 0), "TỦ MẪU A - MCCB MCB công tơ"),
        ("PANEL_NOTES", (10, 115, 0), "TỦ TỔNG 1000A - 5 LỘ RA 3x250A"),
        ("PANEL_NOTES", (10, 135, 0), "SƠ ĐỒ NGUYÊN LÝ"),
        ("PANEL_NOTES", (10, 155, 0), "GHI CHÚ: SL: 02 tủ, TỈ LỆ: 1:50"),
        # Unit/label symbols: SYMBOL_TAG.
        ("PANEL_NOTES", (100, 135, 0), "Q1"),
        ("PANEL_NOTES", (120, 135, 0), "kWh"),
        # Real device information texts: DEVICE_INFO candidates.
        ("PANEL_NOTES", (10, 175, 0), "MCCB 3P 250A"),
        ("PANEL_NOTES", (50, 175, 0), "MCB 1P 16A"),
        ("PANEL_NOTES", (90, 175, 0), "Contactor 3P 25A 220V"),
        ("PANEL_NOTES", (130, 175, 0), "ABN/ABS/ABH250c"),
        ("PANEL_NOTES", (10, 195, 0), "Khởi động từ 22kW"),
    ]
    for layer, point, value in notes_texts:
        modelspace.add_text(
            value, dxfattribs={"layer": layer, "insert": point, "height": 2.5}
        )

    # --- Formatted MTEXT ----------------------------------------------------
    modelspace.add_mtext(
        r"{\fArial|b1;MẶT BÊN}",
        dxfattribs={"layer": "PANEL_NOTES", "insert": (140, 95, 0), "char_height": 2.5},
    )
    modelspace.add_mtext(
        r"{\fTimes New Roman|b0|i1;Đèn báo pha %%C22 220V}",
        dxfattribs={
            "layer": "PANEL_NOTES",
            "insert": (140, 115, 0),
            "char_height": 2.5,
        },
    )

    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        document.write(stream)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, required=True, help="Path to a NEW DXF file"
    )
    arguments = parser.parse_args()
    try:
        create_sample(arguments.output)
    except FileExistsError:
        parser.error("Output already exists; choose a new path to preserve the existing file.")


if __name__ == "__main__":
    main()
