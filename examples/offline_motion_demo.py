"""Run both asset tools on synthetic RGBA pixels. Requires Pillow."""

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gpt-image-2d-assets" / "scripts"))
from asset_tools import assemble, fresh_output, inspect, save_json  # noqa: E402
from motion_review import build  # noqa: E402


def run(output):
    output = fresh_output(output)
    cell = 32
    positions = (4, 12, 20, 12)
    durations = (80, 120, 80, 160)
    source = output / "test-sheet.png"
    sheet = Image.new("RGBA", (cell * len(positions), cell))
    draw = ImageDraw.Draw(sheet)
    frames = []
    for index, (position, duration) in enumerate(zip(positions, durations)):
        left = index * cell
        x = left + position
        draw.rectangle((x, 12, x + 7, 19), fill=(241, 127, 63, 255))
        draw.line((x, 20, x + 7, 20), fill=(241, 127, 63, 128))
        frames.append({
            "source": source.name,
            "crop": [left, 0, left + cell, cell],
            "duration_ms": duration,
        })
    sheet.save(source)

    manifest = output / "sequence.json"
    save_json(manifest, {"canvas": [cell, cell], "repeat": True, "frames": frames})
    inspect(source, output / "alpha")
    assemble(manifest, output / "assembly")

    comparison = output / "comparison.json"
    save_json(comparison, {
        "title": "Synthetic motion check",
        "sequences": [{
            "id": "moving-marker",
            "title": "Moving marker",
            "source_label": "Synthetic RGBA pixels",
            "assembly": "assembly",
        }],
    })
    build(comparison, output / "review")
    return output / "review" / "index.html"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="a new or empty directory")
    args = parser.parse_args()
    try:
        page = run(args.out)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Offline motion demo: {exc}\n")
    print(f"Open {page} to review playback and step through the four test frames.")


if __name__ == "__main__":
    main()
