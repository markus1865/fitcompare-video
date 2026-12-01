#!/usr/bin/env python3
"""Build the example files and the preview images in docs/.

The script writes four GPX files with a shared route part:

    examples/files/ride_a.gpx
    examples/files/ride_b.gpx
    examples/files/ride_c.gpx
    examples/files/ride_d.gpx

The last step writes the preview images in docs/. The real-background
previews use the photos in examples/backgrounds.

The FIT file examples/files/demo.fit is a copy of the synthetic demo.fit from
the gpx-overlay repository. The script does not write it. The two dated FIT
files are real recordings. The script does not write them.

Run from the repository root:

    python examples/make_examples.py
"""

import math
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
FILES = ROOT / "examples" / "files"
BACKGROUNDS = ROOT / "examples" / "backgrounds"
DOCS = ROOT / "docs"
BACKGROUND_FOREST = BACKGROUNDS / "forest-road.jpg"
BACKGROUND_FIELD = BACKGROUNDS / "field-road.jpg"
FIT_2025 = FILES / "2025-09-13_20373014192.fit"
FIT_2026 = FILES / "2026-09-12_24334158539.fit"




















def render_overlay(targets, options, preview_s, overlay: Path):
    """Render a transparent overlay frame for a background photo."""
    command = [
        sys.executable, str(ROOT / "fitcompare_video.py"),
        *targets, *options,
        "--background", "transparent",
        "--width", "1920", "--height", "1080",
        "--preview", str(preview_s),
        "--preview-out", str(overlay),
    ]
    subprocess.run(command, check=True, cwd=ROOT)


def compose_preview(background: Path, overlay: Path, out_path: Path):
    """Put a transparent overlay on a background photo."""
    base = Image.open(background).convert("RGBA")
    front = Image.open(overlay).convert("RGBA")
    if front.size != base.size:
        front = front.resize(base.size)
    base.alpha_composite(front)
    image = base.convert("RGB")
    if out_path.suffix.lower() in (".jpg", ".jpeg"):
        image.save(out_path, quality=90, optimize=True)
    else:
        image.save(out_path)
    overlay.unlink(missing_ok=True)
    print(f"Wrote the preview to {out_path}")


# ---------------------------------------------------------------------------
# Two GPX files with a shared route part
# ---------------------------------------------------------------------------

COURSE_M = 6000.0
SHARED_M = (1000.0, 5000.0)
FILE_SAMPLE_S = 5.0


def course_position(distance_m: float) -> tuple:
    frac = distance_m / COURSE_M
    lat = 48.60 + 0.030 * frac
    lon = 8.90 + 0.050 * frac + 0.006 * math.sin(math.pi * frac)
    return lat, lon


def course_elevation(distance_m: float) -> float:
    frac = distance_m / COURSE_M
    return 240.0 + 100.0 * frac + 8.0 * math.sin(frac * math.pi * 4.0)


def activity_position(distance_m: float, offset_m: float) -> tuple:
    lat, lon = course_position(distance_m)
    if offset_m <= 0:
        return lat, lon
    if SHARED_M[0] <= distance_m <= SHARED_M[1]:
        gap = offset_m
    else:
        edge = min(abs(distance_m - SHARED_M[0]),
                   abs(distance_m - SHARED_M[1]))
        gap = offset_m + 197.0 * min(1.0, edge / 300.0)
    return lat + gap / 111_320.0, lon


def write_gpx(path: Path, name: str, speed: float, start: datetime,
              offset_m: float = 0.0, hr_base: float = 135.0):
    step = speed * FILE_SAMPLE_S
    count = int(math.ceil(COURSE_M / step)) + 1
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<gpx version="1.1" creator="fitcompare-video"',
        '     xmlns="http://www.topografix.com/GPX/1/1"',
        '     xmlns:gpxtpx="http://www.garmin.com/xmlschemas/'
        'TrackPointExtension/v1">',
        '  <trk>',
        f'    <name>{name}</name>',
        '    <type>cycling</type>',
        '    <trkseg>',
    ]
    for index in range(count):
        dist = min(COURSE_M, index * step)
        lat, lon = activity_position(dist, offset_m)
        moment = start + timedelta(seconds=index * FILE_SAMPLE_S)
        ele = course_elevation(dist) + 0.4 * math.sin(index / 3.0)
        hr = int(round(hr_base + 22 * index / max(1, count - 1)))
        lines.append(
            f'      <trkpt lat="{lat:.6f}" lon="{lon:.6f}">'
            f'<ele>{ele:.1f}</ele>'
            f'<time>{moment.strftime("%Y-%m-%dT%H:%M:%SZ")}</time>'
            f'<extensions><gpxtpx:TrackPointExtension>'
            f'<gpxtpx:hr>{hr}</gpxtpx:hr>'
            f'</gpxtpx:TrackPointExtension></extensions>'
            f'</trkpt>')
    lines += ['    </trkseg>', '  </trk>', '</gpx>', '']
    path.write_text("\n".join(lines))


def write_files():
    FILES.mkdir(parents=True, exist_ok=True)
    write_gpx(FILES / "ride_a.gpx", "Ride A", 5.0,
              datetime(2026, 9, 1, 9, 0, 0), 0.0, 135.0)
    write_gpx(FILES / "ride_b.gpx", "Ride B", 5.8,
              datetime(2026, 9, 2, 8, 0, 0), 3.0, 148.0)
    write_gpx(FILES / "ride_c.gpx", "Ride C", 5.4,
              datetime(2026, 9, 3, 7, 30, 0), 6.0, 142.0)
    write_gpx(FILES / "ride_d.gpx", "Ride D", 5.6,
              datetime(2026, 9, 4, 8, 30, 0), 9.0, 155.0)
    print(f"Wrote the activity files to {FILES}")


def write_files_preview():
    DOCS.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable, str(ROOT / "fitcompare_video.py"),
        str(FILES / "ride_a.gpx"), str(FILES / "ride_b.gpx"),
        "--background", "grey",
        "--width", "1920", "--height", "1080",
        "--preview", "300",
        "--preview-out", str(DOCS / "example-files.png"),
    ]
    subprocess.run(command, check=True, cwd=ROOT)
    print(f"Wrote the preview to {DOCS / 'example-files.png'}")


def write_fit_preview():
    DOCS.mkdir(parents=True, exist_ok=True)
    overlay = DOCS / "example-real.overlay.png"
    render_overlay(
        [str(FIT_2025), str(FIT_2026)],
        ["--name-me", "2025 Run", "--name-comp1", "2026 Run"],
        1162.5, overlay)
    compose_preview(BACKGROUND_FOREST, overlay, DOCS / "example-real.jpg")


def write_four_preview():
    DOCS.mkdir(parents=True, exist_ok=True)
    overlay = DOCS / "example-four.overlay.png"
    render_overlay(
        [str(FILES / "ride_a.gpx"), str(FILES / "ride_b.gpx"),
         str(FILES / "ride_c.gpx"), str(FILES / "ride_d.gpx")],
        ["--name-me", "Markus", "--name-comp1", "Anna",
         "--name-comp2", "Bob", "--name-comp3", "Cara"],
        300, overlay)
    compose_preview(BACKGROUND_FIELD, overlay, DOCS / "example-four.jpg")


def write_real_files_preview():
    DOCS.mkdir(parents=True, exist_ok=True)
    overlay = DOCS / "example-real-files.overlay.png"
    render_overlay(
        [str(FILES / "ride_a.gpx"), str(FILES / "ride_b.gpx")],
        ["--name-me", "Ride A", "--name-comp1", "Ride B"],
        300, overlay)
    compose_preview(BACKGROUND_FIELD, overlay,
                    DOCS / "example-real-files.jpg")


def main() -> int:
    write_files()
    write_files_preview()
    write_fit_preview()
    write_four_preview()
    write_real_files_preview()
    return 0


if __name__ == "__main__":
    sys.exit(main())
