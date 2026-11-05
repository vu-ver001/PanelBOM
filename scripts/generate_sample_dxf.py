"""Generate an artificial CAD test case without reading any company files."""

import argparse
from pathlib import Path

import ezdxf


def create_sample(output: Path) -> None:
    """Write a new sample; refuse to overwrite an existing file."""
    document = ezdxf.new("R2018")
    document.header["$LASTSAVEDBY"] = "PanelBOM synthetic generator"
    for name in ("DEMO_PRIMARY_A", "DEMO_PRIMARY_B", "DEMO_COMPARISON_A", "DEMO_NOTES"):
        document.layers.new(name)

    block = document.blocks.new("DEMO_DEVICE")
    block.add_lwpolyline([(0, 0), (6, 0), (6, 4), (0, 4)], close=True)
    for index, tag in enumerate(("TAG", "DEVICE", "POLES", "RATING", "CODE", "UNIT")):
        block.add_attdef(tag, insert=(0, -2 * (index + 1)), height=1)

    modelspace = document.modelspace()
    # Each row is an artificial occurrence, not an electrical design decision.
    rows = [
        ("DEMO_PRIMARY_A", (10, 60), "Q0", "MCCB", "3P", "100A", "DEMO-MCCB-100"),
        ("DEMO_PRIMARY_A", (35, 60), "Q1", "MCB", "1P", "16A", "DEMO-MCB-16"),
        ("DEMO_PRIMARY_A", (60, 60), "Q2", "MCB", "1P", "16A", "DEMO-MCB-16"),
        ("DEMO_PRIMARY_A", (85, 60), "Q3", "MCB", "1P", "", ""),
        ("DEMO_PRIMARY_A", (0, 20), "B0", "MCCB", "3P", "50A", "DEMO-MCCB-50"),
        ("DEMO_PRIMARY_A", (-1, 20), "OUT", "MCB", "1P", "16A", "DEMO-MCB-16"),
        ("DEMO_PRIMARY_B", (220, 60), "Q1", "MCB", "2P", "20A", "DEMO-MCB-20"),
        ("DEMO_COMPARISON_A", (10, 160), "Q0", "MCCB", "3P", "100A", "DEMO-MCCB-100"),
    ]
    for layer, point, tag, device, poles, rating, code in rows:
        reference = modelspace.add_blockref(
            "DEMO_DEVICE", point, dxfattribs={"layer": layer}
        )
        reference.add_auto_attribs(
            {"TAG": tag, "DEVICE": device, "POLES": poles,
             "RATING": rating, "CODE": code, "UNIT": "cái"}
        )

    for x, y in ((0, 0), (200, 0), (0, 100)):
        modelspace.add_lwpolyline(
            [(x, y), (x + 100, y), (x + 100, y + 80), (x, y + 80)],
            close=True, dxfattribs={"layer": "DEMO_NOTES"},
        )
    for value, point in (
        ("TỦ MẪU A - MCCB MCB công tơ", (10, 75)),
        ("TỦ MẪU B", (210, 75)),
        ("BỐ TRÍ ĐỐI CHIẾU A", (10, 175)),
        ("kWh", (65, 20)),
    ):
        modelspace.add_text(
            value, dxfattribs={"layer": "DEMO_NOTES", "insert": point, "height": 2}
        )
    modelspace.add_mtext(
        "Ghi chú mẫu: công tơ chưa xác định\\P=SUM(1,2)",
        dxfattribs={"layer": "DEMO_NOTES", "insert": (10, 40), "char_height": 2},
    )

    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        document.write(stream)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Path to a NEW DXF file")
    arguments = parser.parse_args()
    try:
        create_sample(arguments.output)
    except FileExistsError:
        parser.error("Output already exists; choose a new path to preserve the existing file.")


if __name__ == "__main__":
    main()
