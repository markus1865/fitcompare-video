# Fitcompare Video

[![CI](https://github.com/markus1865/fitcompare-video/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/markus1865/fitcompare-video/actions/workflows/ci.yml)

Make a video overlay from two to four activity files on the same course. The
overlay shows the live time, the pace or speed of each athlete, the gap, a
mini-map, an elevation profile, and a progress bar with one lane for each
athlete.

The input is FIT, GPX, or TCX. The script finds the longest common part of the
routes and renders only that part. The first file is "me". The other files are
the competitors: COMP1, COMP2, and COMP3.

The script uses [gpx_overlay](https://github.com/markus1865/gpx-overlay) as a
library for fonts, colours, number formats, the map geometry, the elevation
profile, and the FIT, GPX, and TCX parsing.

This tool does not use the network.

## Example

![Two real runs over a forest road: table with 2025 Run and 2026 Run, a gap column, a mini-map, an elevation profile, and a progress bar](docs/example-real.jpg)

The image uses the two real FIT runs in `examples/files`. The background is a
photo, because the overlay goes on real video. The overlay itself is
transparent. `examples/make_examples.py` builds the image.

## Four athletes

![Four athletes over a field road: table with Markus, Anna, Bob, and Cara and their gaps to the leader](docs/example-four.jpg)

The files `examples/files/ride_a.gpx` to `ride_d.gpx` share the same course.
The table shows the gap of each athlete to the leader. Use `--name-comp1`,
`--name-comp2`, and `--name-comp3` to set the names.

The example backgrounds are photos from Unsplash. See
[Image credits](#image-credits) for the photographers and the license.

## Features

1. The live race clock in `M:SS.S` or `H:MM:SS.S`.
2. The current pace or speed of each athlete, with an average value.
3. The current heart rate of each athlete, with the average value as a fallback.
4. A table with one row for each athlete. The large column shows the pace or
   speed. A subtitle below it shows the average and the heart rate. The gap
   column shows the time behind the leader in the same large type. Green
   `0.0 s` means the leader. Red `+X.X s` means the athlete is behind.
5. A mini-map with one position dot for each athlete on one course line. The
   finish marker is shared.
6. An elevation profile with one playhead for each athlete.
7. A progress bar on any edge, with one lane for each athlete. Only the
   covered part of the bar is filled. The distance counter sits at the head
   of each lane.
8. Layout presets for 16:9, 9:16, and 1:1, at Full HD or 4K.
9. Separate side choices for the card, the map, and the graph. This keeps
   source footage clear.
10. A single-frame preview mode for fast layout checks.
11. A transparent VP9 WebM or H.265 file with alpha, or an opaque H.264 MP4.
12. A comparison of two to four local FIT, GPX, or TCX files. It finds the
    common part of the routes and renders only that part.
13. No network access and no login.

## Requirements

1. Python 3.10 or later.
2. The Python packages `pillow`, `numpy`, `opencv-python-headless`, and
   `gpxpy`.
3. `gpx_overlay.py` from the gpx-overlay repository, version 0.3.0 or later.
   The script imports this file.
4. `fitparse`, only for FIT files.
5. FFmpeg with `libx264`. H.265 with alpha needs `libx265` and `prores_ks`.
   VP9 WebM needs `libvpx-vp9`.
6. A bold TrueType font. The font lookup comes from gpx_overlay. Use `--font`
   to set a font file.

## Install

Install the Python packages:

```bash
pip install pillow numpy opencv-python-headless gpxpy
pip install fitparse    # only for FIT files
```

Get the gpx_overlay file. The script looks in its own folder and in `~/bin`:

```bash
git clone https://github.com/markus1865/gpx-overlay.git ~/src/gpx-overlay
ln -s ~/src/gpx-overlay/gpx_overlay.py ~/bin/gpx_overlay.py
```

Check the version. TCX support needs 0.3.0 or later:

```bash
python ~/src/gpx-overlay/gpx_overlay.py --version
```

Check that FFmpeg has the encoders:

```bash
ffmpeg -hide_banner -encoders | grep -E 'libx264|libx265|libvpx-vp9|prores_ks'
```

## Use

The script compares two to four local activity files. The first file is "me".
The other files are the competitors.

```bash
python fitcompare_video.py my_ride.fit friend_ride.fit
python fitcompare_video.py me.gpx anna.gpx bob.gpx cara.gpx
python fitcompare_video.py me.fit anna.fit bob.fit --match-tolerance 50
python fitcompare_video.py my_run.tcx friend_run.tcx --dump
```

The default pill text is `ME` for you and `COMP1`, `COMP2`, and `COMP3` for the
competitors. Give each competitor a name with `--name-comp1`,
`--name-comp2`, and `--name-comp3`. The pill shows the name in capital
letters when no label is set. A name stops after 12 characters. Use
`--label-comp2` to set only the short pill text.

```bash
python fitcompare_video.py me.fit anna.fit bob.fit \
    --name-comp1 Anna --name-comp2 Bob
python fitcompare_video.py me.gpx anna.gpx bob.gpx cara.gpx \
    --name-me Markus --name-comp1 Anna --name-comp2 Bob --name-comp3 Cara
```

The card is a table. Each row has the athlete pill, the current pace or
speed in large type, and a subtitle with the average and the heart rate. The
gap to the leader follows in large type. The columns line up for two or four
athletes. The gap is the time that the athlete needs to reach the current
position of the leader. The leader shows `0.0 s` in green. An athlete behind
the leader shows `+X.X s` in red. When the progress bar is hidden, the table
adds a distance column.

The progress bar has one lane for each athlete. Only the covered part is
colored. The uncovered part is transparent, so the source video shows
through. The distance counter sits at the head of each lane.

The files can start and stop at different points. The script finds the longest
part of the route that every file shares, and renders only that part. The race
clock starts at 0 when each athlete enters the common part. The finish is the
end of the common part.

The match needs two conditions:

1. The routes go in the same direction.
2. The gap between the GPS lines is no more than `--match-tolerance`. The
   default is 30 m.

The shortest accepted match is 200 m. Use `--min-match` to change it. A
cycling file uses speed by default. A running file uses pace. Use
`--stat-mode` to choose the other mode.

The script prints the match before it renders:

```text
🔗  Common portion: 3.42 km
   ME    : 0.98 km → 4.40 km of 5.01 km
   COMP1 : 0.92 km → 4.34 km of 5.13 km
```

Use `--dump` to get the match and the parsed data as JSON. The default output
name is `h2h_<first>_vs_<second>.<ext>`. With more than two files, the name
ends in `_and_<count>_more`.

Common commands:

```bash
# Check the layout with one PNG frame
python fitcompare_video.py me.fit friend.fit --preview 40

# Vertical video for a phone
python fitcompare_video.py me.fit friend.fit --aspect 9:16 --resolution 4k

# Opaque MP4 for a video editor that has no alpha support
python fitcompare_video.py me.fit friend.fit --background black --codec h264

# Move the card to the right, and the other overlays to the left
python fitcompare_video.py me.fit friend.fit --card-side right --overlay-side left

# Use imperial units and show speed
python fitcompare_video.py me.fit friend.fit --units imperial --stat-mode speed
```

The default codec is VP9 WebM for a transparent background and H.264 for an
opaque background. The output suffix must match the codec. Use `.webm` for VP9
and `.mp4` for H.264 or H.265.

VP9 is much slower than H.264. Use `--encode-speed fast` when the render time
matters more than the file size. The file becomes larger, the picture stays the
same.

```bash
python fitcompare_video.py me.fit friend.fit --encode-speed fast
```

![Two GPX files over a field road: table with Ride A and Ride B and a gap column, a mini-map, an elevation profile, and a progress bar](docs/example-real-files.jpg)

The files `examples/files/ride_a.gpx` to `ride_d.gpx` are synthetic. They start
on different lines, share a part of the course, and then split again. The
script renders only the shared part. `examples/make_examples.py` builds the
files and the images. The file `examples/files/demo.fit` is a synthetic FIT
file.

The files `examples/files/2025-09-13_20373014192.fit` and
`examples/files/2026-09-12_24334158539.fit` are two real runs on the same
course. The tests use them for the end-to-end FIT check.

## Options

| Option | Default | Description |
| --- | --- | --- |
| `TARGET` | required | The first activity file (FIT, GPX, or TCX). |
| `COMPARE...` | none | One to three more activity files. The first file is "me". |
| `--dump` | off | Print the parsed summary and the JSON result, then exit. |
| `--match-tolerance METRES` | `30` | Largest gap between two points of a route match. |
| `--min-match METRES` | `200` | Shortest common part to accept. |
| `--output PATH` | generated name | Output path. |
| `--codec {h264,hevc,webm}` | from the background | Video codec. |
| `--encode-speed {best,balanced,fast}` | `balanced` | VP9 encoder speed. `fast` is the quickest and writes the largest file. |
| `--resolution {fullhd,4k}` | `fullhd` | Output size preset. |
| `--aspect {16:9,9:16,1:1}` | `16:9` | Canvas shape. |
| `--width PX` | from the aspect | Video width. |
| `--height PX` | from the aspect | Video height. |
| `--fps N` | `30` | Frames per second. |
| `--speed FACTOR` | `1.0` | Playback speed. `2.0` halves the duration. |
| `--clip-length SECONDS` | full race | Render only the first N seconds. |
| `--preview TIME` | off | Write one PNG frame at this race time. |
| `--preview-out PATH` | `h2h_<a>_vs_<b>_preview.png` | Preview path. |
| `--pre-roll SECONDS` | `1.0` | Time before the start. |
| `--hold SECONDS` | `3.0` | Time after the finish. |
| `--units {metric,imperial}` | `metric` | Units for the text. |
| `--stat-mode {pace,speed}` | from the sport | Show pace or speed. Cycling uses speed. Running uses pace. Without a sport, the average speed decides. |
| `--overlay-side {left,right}` | `left` | Edge for all overlays. |
| `--card-side {left,right}` | from `--overlay-side` | Edge for the compare card. |
| `--map-side {left,right}` | from `--overlay-side` | Edge for the mini-map. |
| `--graph-side {left,right}` | from `--overlay-side` | Edge for the graph. |
| `--map-size PX` | scaled from the canvas | Mini-map side length. |
| `--graph-width PX` | scaled from the canvas | Graph width. |
| `--graph-height PX` | scaled from the canvas | Graph height. |
| `--show-name` | off | Show the route name in the card. |
| `--position {top,bottom,left,right}` | `top` | Progress bar edge. |
| `--no-map` | off | Hide the mini-map. |
| `--no-graph` | off | Hide the elevation graph. |
| `--no-progress` | off | Hide the progress bar. |
| `--label-me TEXT` | `ME` | Pill text for your effort. |
| `--label-rival TEXT` | `COMP1` | Pill text for competitor 1. |
| `--label-comp2 TEXT` | `COMP2` | Pill text for competitor 2. |
| `--label-comp3 TEXT` | `COMP3` | Pill text for competitor 3. |
| `--name-me TEXT` | file name | Your name for the summary and dump. The pill uses the name when no label is set. |
| `--name-comp1 TEXT` | file name | Name for competitor 1. |
| `--name-comp2 TEXT` | file name | Name for competitor 2. |
| `--name-comp3 TEXT` | file name | Name for competitor 3. |
| `--font PATH` | auto | TrueType font file. |
| `--font-size PX` | scaled from the canvas | Base font size. |
| `--outline-width PX` | scaled from the canvas | Text outline thickness. |
| `--accent-color R,G,B` | `252,82,2` | Your colour. |
| `--rival-color R,G,B` | `64,156,255` | Colour of competitor 1. |
| `--comp2-color R,G,B` | `60,200,120` | Colour of competitor 2. |
| `--comp3-color R,G,B` | `190,120,255` | Colour of competitor 3. |
| `--text-color R,G,B` | white | Text colour. It is black on a white background. |
| `--background {transparent,greenscreen,green,grey,gray,black,white,blue}` | `transparent` | Canvas background. |
| `--version` | | Print the version and exit. |

## Background and codec

| Background | Codec | Output |
| --- | --- | --- |
| `transparent` | `webm` | VP9 WebM with alpha. |
| `transparent` | `hevc` | H.265 MP4 with alpha, and a ProRes 4444 MOV fallback. |
| opaque | `h264` | H.264 MP4. This file has the best player support. |

H.264 cannot store alpha. The script stops with an error if you combine the two.

## Library use

The module also exposes the shared CLI pipeline. A wrapper can build a
`HeadToHead` race from another data source and use the same checks, style,
layout, and encoder:

1. `validate_args(args)` checks the numeric options.
2. `configure_style(args)` sets the colours.
3. `print_race(race, overlap)` prints the summary.
4. `print_dump(race, mode, overlap)` prints the JSON result.
5. `file_output_bases(race)` returns the default file names.
6. `render_race(race, args, output_base, preview_base)` writes the preview or
   the video. It returns `preview` or `video`.

The `strava-compare-video` wrapper uses these functions. Change the shared path
here, not in a wrapper.

## Tests

The tests use the synthetic GPX files and two real FIT files. They need no
network. A short video test needs FFmpeg. The FIT tests need `fitparse`. The
TCX tests need gpx_overlay 0.3.0 or later. The multi-file test uses four TCX
files and checks the four lanes, the four names, the gap column, and the JSON
dump.

```bash
python -m unittest discover -s tests -v
```

The automatic tests in GitHub Actions run on Python 3.10 to 3.13. The `test`
check runs the automatic tests and the smoke test on every push and pull
request.

## Image credits

The example images use two photos from Unsplash. The Unsplash License allows
free use, including commercial use.

1. `docs/example-real.jpg` uses "Empty road between trees on forest" by
   Sebastian Unrau.
   https://unsplash.com/photos/empty-road-between-trees-on-forest-v4e3JI7DDHI
2. `docs/example-four.jpg` and `docs/example-real-files.jpg` use "A gravel road
   leads through a foggy field at dawn" by Margo Evardson.
   https://unsplash.com/photos/a-gravel-road-leads-through-a-foggy-field-at-dawn-dsZ6l3AkiE8

License: https://unsplash.com/license

## Contributing

1. Read [CONTRIBUTING.md](CONTRIBUTING.md) first.
2. Open a pull request against `main`. The `test` check must pass.
3. The repository owner can push directly to `main`.
4. Report a security problem in private. Read [SECURITY.md](SECURITY.md).

## Licence

MIT. See [LICENSE](LICENSE).
