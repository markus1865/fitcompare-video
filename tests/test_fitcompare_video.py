"""Automatic tests for fitcompare_video.py.

The tests use the files in examples/files. Two of those files are real FIT
recordings. They need no network. Run from the repository root:

    python -m unittest discover -s tests -v
"""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np
from PIL import Image

import fitcompare_video as h

FILES = ROOT / "examples" / "files"
RIDE_A = FILES / "ride_a.gpx"
RIDE_B = FILES / "ride_b.gpx"
DEMO_FIT = FILES / "demo.fit"
FIT_2025 = FILES / "2025-09-13_20373014192.fit"
FIT_2026 = FILES / "2026-09-12_24334158539.fit"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def has_x264():
    """Return True when FFmpeg can encode H.264."""
    binary = shutil.which("ffmpeg")
    if not binary:
        return False
    try:
        result = subprocess.run([binary, "-hide_banner", "-encoders"],
                                capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return "libx264" in result.stdout


HAS_X264 = has_x264()


def quiet():
    return contextlib.redirect_stdout(io.StringIO())




def make_args(**overrides):
    """Return a parser namespace with safe defaults for a local test."""
    args = h.build_parser().parse_args([])
    args.accent_color = h.ME_COLOR
    args.rival_color = h.RIVAL_COLOR
    args.text_color = (255, 255, 255, 255)
    args.width = 640
    args.height = 360
    args.outline_width = 1
    args.stat_mode = "pace"
    for key, value in overrides.items():
        setattr(args, key, value)
    return args




def make_race(args=None):
    args = args or make_args()
    me = h.build_track(simple_streams(400.0), None, "ME", h.ME_COLOR)
    rival = h.build_track(simple_streams(410.0), None, "COMP1",
                          h.RIVAL_COLOR)
    return h.HeadToHead(simple_profile(), me, rival), args


def make_renderer(**overrides):
    args = make_args(**overrides)
    race, args = make_race(args)
    has_graph = not args.no_graph and bool(race.profile.elevation_m)
    name = race.profile.name if args.show_name else ""
    layout = h.build_layout(args, not args.no_map, has_graph, name,
                            labels=[track.label for track in race.tracks],
                            track_count=len(race.tracks))
    return h.FrameRenderer(race, args, layout), args, race, layout


def run_main(argv):
    """Run main() and return (exit code or None, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    code = None
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = h.main(argv)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def simple_profile():
    return h.SegmentProfile(
        name="Test Climb",
        segment_id=1,
        lat=[48.0, 48.001],
        lon=[9.0, 9.001],
        distance_m=[0.0, 1000.0],
        elevation_m=[100.0, 200.0],
    )


def simple_streams(elapsed, speed=None):
    return {
        "latlng": [[48.0, 9.0], [48.001, 9.001]],
        "time": [0, elapsed],
        "distance": [0.0, 1000.0],
        "speed": speed if speed is not None else [1000.0 / elapsed] * 2,
    }


def make_race_pair(me_time=100.0, rival_time=110.0):
    me = h.build_track(simple_streams(me_time), None, "ME", h.ME_COLOR)
    rival = h.build_track(simple_streams(rival_time), None, "CR",
                          h.RIVAL_COLOR)
    return h.HeadToHead(simple_profile(), me, rival)


def make_multi_race(times=(100.0, 110.0, 120.0)):
    labels = ("ME", "COMP1", "COMP2", "COMP3")
    colors = (h.ME_COLOR, h.RIVAL_COLOR, h.COMP2_COLOR, h.COMP3_COLOR)
    tracks = [h.build_track(simple_streams(seconds), None, labels[index],
                            colors[index])
              for index, seconds in enumerate(times)]
    return h.HeadToHead(simple_profile(), tracks[0], competitors=tracks[1:])






class FormattingTests(unittest.TestCase):
    def test_clock(self):
        self.assertEqual(h.fmt_clock(0), "0:00.0")
        self.assertEqual(h.fmt_clock(65.4), "1:05.4")
        self.assertEqual(h.fmt_clock(3725.1), "1:02:05.1")
        self.assertEqual(h.fmt_clock(-3), "0:00.0")

    def test_clock_bad_value(self):
        self.assertEqual(h.fmt_clock(None), "--")
        self.assertEqual(h.fmt_clock("bad"), "--")

    def test_clock_rounds_up_to_the_next_second(self):
        self.assertEqual(h.fmt_clock(59.94), "0:59.9")
        self.assertEqual(h.fmt_clock(59.96), "1:00.0")
        self.assertEqual(h.fmt_clock(3599.96), "1:00:00.0")

    def test_metres_metric(self):
        self.assertEqual(h.fmt_metres(500), "500 m")
        self.assertEqual(h.fmt_metres(1500), "1.50 km")

    def test_metres_imperial(self):
        self.assertEqual(h.fmt_metres(100, "imperial"), "328 ft")
        self.assertEqual(h.fmt_metres(1609.344, "imperial"), "1.00 mi")

    def test_short_time(self):
        self.assertEqual(h.fmt_short_time(164), "2:44")
        self.assertEqual(h.fmt_short_time(3725), "1:02:05")
        self.assertEqual(h.fmt_short_time(-1), "0:00")
        self.assertEqual(h.fmt_short_time(59.6), "1:00")

    def test_slugify(self):
        self.assertEqual(h.slugify("B464 Climb"), "b464_climb")
        self.assertEqual(h.slugify("Tour de France!"), "tour_de_france")
        self.assertEqual(h.slugify("???"), "segment")

    def test_parse_colour(self):
        self.assertEqual(h.parse_colour("252,82,2"), (252, 82, 2, 255))
        self.assertEqual(h.parse_colour(" 1 , 2 , 3 "), (1, 2, 3, 255))

    def test_parse_colour_rejects_bad_values(self):
        for text in ("red", "300,0,0", "1,2", "1,2,3,4"):
            with self.subTest(text=text):
                with self.assertRaises(SystemExit):
                    h.parse_colour(text)








class ProfileTests(unittest.TestCase):
    def test_lengths(self):
        profile = h.SegmentProfile(
            name="Climb", segment_id=None,
            lat=[48.0, 48.1, 48.2], lon=[9.0, 9.1, 9.2],
            distance_m=[10.0, 110.0, 310.0],
            elevation_m=[10.0, 40.0, 20.0],
        )
        self.assertEqual(profile.length_m, 300.0)
        self.assertEqual(profile.ascent_m, 30.0)
        self.assertEqual(profile.descent_m, 20.0)
        self.assertEqual(profile.net_gain_m, 10.0)
        self.assertAlmostEqual(profile.grade_pct, 10.0 / 300.0 * 100.0)

    def test_elevation_at(self):
        profile = h.SegmentProfile(
            name="Climb", segment_id=None, lat=[], lon=[],
            distance_m=[0.0, 100.0, 300.0],
            elevation_m=[10.0, 40.0, 20.0],
        )
        self.assertAlmostEqual(profile.elevation_at(0.0), 10.0)
        self.assertAlmostEqual(profile.elevation_at(0.5), 40.0)
        self.assertAlmostEqual(profile.elevation_at(0.75), 30.0)
        self.assertAlmostEqual(profile.elevation_at(1.0), 20.0)

    def test_empty_profile(self):
        profile = h.SegmentProfile("Empty", None, [], [], [], [])
        self.assertEqual(profile.length_m, 0.0)
        self.assertEqual(profile.ascent_m, 0.0)
        self.assertEqual(profile.net_gain_m, 0.0)
        self.assertEqual(profile.grade_pct, 0.0)
        self.assertEqual(profile.elevation_at(0.5), 0.0)


class TrackTests(unittest.TestCase):
    def setUp(self):
        self.streams = {
            "latlng": [[48.0 + i * 0.001, 9.0] for i in range(5)],
            "time": [0, 10, 20, 30, 40],
            "distance": [0.0, 5.0, 15.0, 30.0, 50.0],
            "heartrate": [100, 110, 120, 130, 140],
            "power": [200, 220, 240, 260, 280],
        }

    def test_normalised_progress(self):
        track = h.build_track(self.streams, None, "ME", h.ME_COLOR)
        self.assertEqual(track.label, "ME")
        self.assertEqual(track.elapsed, 40.0)
        self.assertEqual(track.p[0], 0.0)
        self.assertEqual(track.p[-1], 1.0)
        self.assertTrue(np.all(np.diff(track.p) >= 0))

    def test_speed_fallback_is_smoothed(self):
        track = h.build_track(self.streams, None, "ME", h.ME_COLOR)
        expected = [0.6, 0.8, 1.1, 1.4, 1.7]
        self.assertTrue(np.allclose(track.speed, expected))

    def test_samples_at_progress(self):
        track = h.build_track(self.streams, None, "ME", h.ME_COLOR)
        self.assertAlmostEqual(track.progress_at(20), 0.3)
        self.assertAlmostEqual(track.time_at(0.3), 20.0)
        self.assertAlmostEqual(track.time_at(0.5), 80.0 / 3.0)
        self.assertAlmostEqual(track.speed_at(0.3), 1.1)
        self.assertEqual(track.hr_at(0.6), 130)
        self.assertEqual(track.power_at(0.5), 253)

    def test_clamped_samples(self):
        track = h.build_track(self.streams, None, "ME", h.ME_COLOR)
        self.assertEqual(track.progress_at(-5), 0.0)
        self.assertEqual(track.progress_at(1000), 1.0)
        self.assertEqual(track.time_at(-1), 0.0)
        self.assertEqual(track.time_at(2), 40.0)

    def test_missing_power(self):
        streams = dict(self.streams)
        streams.pop("power")
        track = h.build_track(streams, None, "ME", h.ME_COLOR)
        self.assertIsNone(track.power)
        self.assertIsNone(track.power_at(0.5))

    def test_wrong_length_stream_is_dropped(self):
        streams = dict(self.streams)
        streams["heartrate"] = [100, 110]
        streams["power"] = [200, 220]
        track = h.build_track(streams, None, "ME", h.ME_COLOR)
        self.assertIsNone(track.hr)
        self.assertIsNone(track.power)

    def test_roster_values(self):
        roster = h.RosterEntry(
            effort_id=1001, athlete_id=9001, name="Alex Example",
            elapsed_s=40.0, avg_hr=150.0, avg_watts=300.0,
            date="Mar 14, 2026", has_watts=True,
        )
        track = h.build_track(self.streams, roster, "ME", h.ME_COLOR)
        self.assertEqual(track.name, "Alex Example")
        self.assertEqual(track.effort_id, 1001)
        self.assertEqual(track.avg_hr, 150.0)
        self.assertEqual(track.avg_watts, 300.0)

    def test_watts_without_power_data(self):
        roster = h.RosterEntry(
            effort_id=1001, athlete_id=9001, name="Alex Example",
            elapsed_s=40.0, avg_hr=None, avg_watts=300.0,
            date="", has_watts=False,
        )
        track = h.build_track(self.streams, roster, "ME", h.ME_COLOR)
        self.assertIsNone(track.avg_watts)

    def test_elapsed_mismatch_warning(self):
        roster = h.RosterEntry(
            effort_id=1001, athlete_id=9001, name="Alex Example",
            elapsed_s=100.0, avg_hr=None, avg_watts=None,
            date="", has_watts=False,
        )
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            h.build_track(self.streams, roster, "ME", h.ME_COLOR)
        self.assertIn("stream ends at 40 s", out.getvalue())

    def test_duplicate_progress_points(self):
        streams = {
            "latlng": [[48.0, 9.0], [48.0, 9.0], [48.001, 9.001]],
            "time": [0, 5, 10],
            "distance": [0.0, 0.0, 10.0],
        }
        track = h.build_track(streams, None, "ME", h.ME_COLOR)
        self.assertAlmostEqual(track.time_at(0.5), 5.0)
        self.assertAlmostEqual(track.progress_at(5), 0.0)


class HeadToHeadTests(unittest.TestCase):
    def test_me_leads(self):
        race = make_race_pair()
        state = race.state_at(50)
        self.assertAlmostEqual(state.p_me, 0.5)
        self.assertAlmostEqual(state.p_rival, 50.0 / 110.0)
        self.assertAlmostEqual(state.gaps_to_leader[0], 0.0)
        self.assertAlmostEqual(state.gaps_to_leader[1], 5.0)

    def test_start_is_even(self):
        race = make_race_pair()
        state = race.state_at(0)
        self.assertTrue(all(gap == 0.0 for gap in state.gaps_to_leader))
        self.assertFalse(state.final)

    def test_final_state(self):
        race = make_race_pair()
        state = race.state_at(1000)
        self.assertTrue(state.final)
        self.assertEqual(state.p_me, 1.0)
        self.assertEqual(state.p_rival, 1.0)
        self.assertEqual(state.t, 110.0)

    def test_rival_leads(self):
        race = make_race_pair(me_time=110.0, rival_time=100.0)
        state = race.state_at(50)
        self.assertAlmostEqual(state.gaps_to_leader[0], 5.0)
        self.assertAlmostEqual(state.gaps_to_leader[1], 0.0)

    def test_display_length(self):
        race = make_race_pair()
        race = h.HeadToHead(simple_profile(), race.me, race.rival,
                            display_length_m=2000.0)
        self.assertEqual(race.length_m, 2000.0)

    def test_length_falls_back_to_tracks(self):
        profile = h.SegmentProfile("Empty", None, [], [], [], [])
        me = h.build_track(simple_streams(100.0), None, "ME",
                           h.ME_COLOR)
        rival = h.build_track(simple_streams(110.0), None, "CR",
                              h.RIVAL_COLOR)
        race = h.HeadToHead(profile, me, rival)
        self.assertEqual(race.length_m, 1000.0)

    def test_multiple_tracks(self):
        race = make_multi_race()
        state = race.state_at(50)
        self.assertEqual(len(race.tracks), 3)
        self.assertEqual(len(state.progress), 3)
        self.assertAlmostEqual(state.p_me, 0.5)
        self.assertAlmostEqual(state.p_rival, 50.0 / 110.0)
        self.assertAlmostEqual(state.progress[2], 50.0 / 120.0)
        self.assertAlmostEqual(state.gaps_to_leader[0], 0.0)
        self.assertAlmostEqual(state.gaps_to_leader[1], 5.0)
        self.assertAlmostEqual(state.gaps_to_leader[2], 10.0)

    def test_gaps_use_the_leader(self):
        race = make_multi_race(times=(110.0, 120.0, 100.0))
        state = race.state_at(50)
        self.assertAlmostEqual(state.gaps_to_leader[0], 5.0)
        self.assertAlmostEqual(state.gaps_to_leader[1], 10.0)
        self.assertAlmostEqual(state.gaps_to_leader[2], 0.0)

    def test_gaps_at_the_finish(self):
        race = make_multi_race(times=(100.0, 120.0, 90.0))
        self.assertEqual(race.competitors[1].elapsed, 90.0)
        state = race.state_at(1000)
        self.assertTrue(state.final)
        self.assertAlmostEqual(state.gaps_to_leader[0], 10.0)
        self.assertAlmostEqual(state.gaps_to_leader[1], 30.0)
        self.assertAlmostEqual(state.gaps_to_leader[2], 0.0)


class SummaryTests(unittest.TestCase):
    def summary(self, race):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            h.print_summary(race)
        return out.getvalue()

    def test_gap_column_for_me(self):
        text = self.summary(make_race_pair(me_time=100.0,
                                           rival_time=110.0))
        self.assertIn("Effort ME  1:40  2 points  0.0 s", text)
        self.assertIn("Effort CR  1:50  2 points  +10.0 s", text)

    def test_gap_column_when_me_is_behind(self):
        text = self.summary(make_race_pair(me_time=110.0,
                                           rival_time=100.0))
        self.assertIn("Effort ME  1:50  2 points  +10.0 s", text)
        self.assertIn("Effort CR  1:40  2 points  0.0 s", text)










class LayoutTests(unittest.TestCase):
    def test_card_on_the_left(self):
        args = make_args()
        layout = h.build_layout(args, False, False)
        x, y, width, height = layout.card
        self.assertEqual(x, layout.margin)
        self.assertEqual(width, layout.metrics.width)
        self.assertEqual(height, layout.metrics.height)
        self.assertIsNone(layout.map)
        self.assertIsNone(layout.profile)

    def test_card_on_the_right(self):
        args = make_args(overlay_side="right")
        layout = h.build_layout(args, False, False)
        x, y, width, height = layout.card
        self.assertEqual(x + width, args.width - layout.margin)

    def test_map_and_graph(self):
        args = make_args()
        layout = h.build_layout(args, True, True)
        self.assertEqual(layout.map[2], layout.map[3])
        self.assertEqual(layout.profile[2], 160)
        self.assertEqual(layout.profile[3], 60)

    def test_bar_thickness_scales_with_the_canvas(self):
        small = h.build_layout(make_args(width=640, height=360), False, False)
        big = h.build_layout(make_args(width=1920, height=1080), False, False)
        self.assertGreaterEqual(small.bar_thickness, 24)
        self.assertGreater(big.bar_thickness, small.bar_thickness)

    def test_name_row_increases_the_card(self):
        args = make_args(show_name=True)
        layout = h.build_layout(args, False, False,
                                "Demo Summit Climb")
        self.assertGreater(layout.metrics.name_row, 0)
        plain = h.build_layout(make_args(), False, False)
        self.assertGreater(layout.metrics.height, plain.metrics.height)

    def test_time_gap_before_the_header(self):
        layout = h.build_layout(make_args(), False, False)
        self.assertGreaterEqual(layout.metrics.time_gap, 12)

    def test_bar_position(self):
        for edge in ("top", "bottom", "left", "right"):
            with self.subTest(edge=edge):
                args = make_args(position=edge)
                layout = h.build_layout(args, False, False)
                self.assertEqual(layout.bar_edge, edge)
                self.assertGreater(layout.card[1], 0)


class RenderTests(unittest.TestCase):
    def test_canvas_size_and_alpha(self):
        renderer, args, race, layout = make_renderer()
        image = renderer.render_image(186)
        self.assertEqual(image.size, (640, 360))
        self.assertEqual(image.mode, "RGBA")
        self.assertEqual(image.getpixel((600, 300)), (0, 0, 0, 0))

    def test_opaque_backgrounds(self):
        for name, colour in (("black", (0, 0, 0, 255)),
                             ("grey", (128, 128, 128, 255)),
                             ("white", (255, 255, 255, 255))):
            with self.subTest(name=name):
                renderer, args, race, layout = make_renderer(
                    background=name)
                image = renderer.render_image(0)
                self.assertEqual(image.getpixel((600, 300)), colour)

    def test_progress_bar_colours(self):
        renderer, args, race, layout = make_renderer()
        image = renderer.render_image(186)
        mid = layout.bar_thickness // 2
        self.assertEqual(image.getpixel((5, 1)), h.ME_COLOR)
        self.assertEqual(image.getpixel((5, mid + 2)), h.RIVAL_COLOR)

    def test_uncovered_bar_is_transparent(self):
        renderer, args, race, layout = make_renderer()
        image = renderer.render_image(186)
        self.assertEqual(image.getpixel((layout.width - 5, 1)),
                         (0, 0, 0, 0))

    def test_progress_bar_can_be_hidden(self):
        renderer, args, race, layout = make_renderer(no_progress=True)
        image = renderer.render_image(186)
        self.assertEqual(image.getpixel((5, 1)), (0, 0, 0, 0))

    def test_render_returns_bgra_bytes(self):
        renderer, args, race, layout = make_renderer()
        data = renderer.render(186)
        self.assertEqual(len(data), 640 * 360 * 4)

    def test_map_and_graph(self):
        renderer, args, race, layout = make_renderer()
        self.assertIsNotNone(renderer.map)
        self.assertIsNotNone(renderer.profile)
        mapped = renderer.map.render_state((0.2, 0.5))
        marked = renderer.profile.render_marks((0.3, 0.6))
        self.assertEqual(mapped.size, (layout.map[2], layout.map[3]))
        self.assertEqual(marked.size, (layout.profile[2], layout.profile[3]))

    def test_map_and_graph_can_be_hidden(self):
        renderer, args, race, layout = make_renderer(
            no_map=True, no_graph=True)
        self.assertIsNone(renderer.map)
        self.assertIsNone(renderer.profile)

    def test_seek_backwards_on_the_map(self):
        renderer, args, race, layout = make_renderer()
        renderer.map.render_state((0.8, 0.8))
        image = renderer.map.render_state((0.1, 0.1))
        self.assertEqual(image.size, (layout.map[2], layout.map[3]))

    def test_speed_mode(self):
        renderer, args, race, layout = make_renderer(
            stat_mode="speed", units="imperial")
        self.assertIn("mph", renderer._main_value(race.me, 0.5))
        self.assertIn("mph", renderer._avg_value(race.me, 0.5))

    def test_pace_mode(self):
        renderer, args, race, layout = make_renderer()
        self.assertIn("/km", renderer._main_value(race.me, 0.5))
        self.assertIn("/km", renderer._avg_value(race.me, 0.5))

    def test_unknown_background_is_transparent(self):
        renderer, args, race, layout = make_renderer(background="unknown")
        self.assertEqual(renderer.render_image(0).getpixel((600, 300)),
                         (0, 0, 0, 0))

    def test_preview_file(self):
        renderer, args, race, layout = make_renderer()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "preview.png"
            with quiet():
                h.write_preview(renderer, 186, path)
            data = path.read_bytes()
            self.assertTrue(data.startswith(PNG_MAGIC))
            self.assertGreater(len(data), 1000)
            with Image.open(path) as image:
                self.assertEqual(image.size, (640, 360))


def write_tcx(path, distance_m=380.0, step_m=20.0, speed=5.0,
              lat0=48.6, lon0=8.9, offset=0.0):
    """Write a small TCX file with positions, heart rate, and power."""
    count = int(distance_m / step_m) + 1
    start = datetime(2026, 9, 1, 9, 0, 0)
    points = []
    for index in range(count):
        moment = start + timedelta(seconds=index * step_m / speed)
        lat = lat0 + offset + index * step_m / 111320.0
        points.append(f"""    <Trackpoint>
     <Time>{moment.strftime('%Y-%m-%dT%H:%M:%SZ')}</Time>
     <Position>
      <LatitudeDegrees>{lat:.6f}</LatitudeDegrees>
      <LongitudeDegrees>{lon0:.6f}</LongitudeDegrees>
     </Position>
     <AltitudeMeters>{300.0 + index:.1f}</AltitudeMeters>
     <DistanceMeters>{index * step_m:.1f}</DistanceMeters>
     <HeartRateBpm><Value>{140 + index}</Value></HeartRateBpm>
     <Extensions>
      <TPX xmlns="http://www.garmin.com/xmlschemas/ActivityExtension/v2">
       <Speed>{speed}</Speed><Watts>{300 + index}</Watts>
      </TPX>
     </Extensions>
    </Trackpoint>""")
    path.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<TrainingCenterDatabase
    xmlns="http://www.garmin.com/xmlschemas/TrainingCenterDatabase/v2">
 <Activities><Activity Sport="Running">
  <Id>2026-09-01T09:00:00Z</Id>
  <Lap StartTime="2026-09-01T09:00:00Z">
   <TotalTimeSeconds>80</TotalTimeSeconds>
   <DistanceMeters>{distance_m:.1f}</DistanceMeters>
   <Track>
{chr(10).join(points)}
   </Track>
  </Lap>
 </Activity></Activities>
</TrainingCenterDatabase>
""")


def make_loop_route(name, laps=2, radius_m=800.0, step_m=10.0,
                    shift_m=0.0):
    """Build a circular route with one or more laps."""
    count = int(round(2.0 * np.pi * radius_m / step_m))
    turn = np.linspace(0.0, 2.0 * np.pi, count, endpoint=False)
    x = (radius_m + shift_m) * np.cos(turn)
    y = (radius_m + shift_m) * np.sin(turn)
    lat0, lon0 = 48.0, 8.0
    lat = lat0 + y / 111320.0
    lon = lon0 + x / (111320.0 * np.cos(np.radians(lat0)))
    lat = np.tile(lat, laps)
    lon = np.tile(lon, laps)
    dist = np.zeros(len(lat))
    for index in range(1, len(lat)):
        dist[index] = dist[index - 1] + h.g.haversine(
            lat[index - 1], lon[index - 1], lat[index], lon[index])
    return h.Route(name=name, time=dist / 4.5, dist=dist, lat=lat, lon=lon,
                   ele=None, hr=None, power=None, sport="running")


class ActivityFileTests(unittest.TestCase):
    def test_file_names(self):
        for name in ("a.gpx", "a.fit", "a.tcx", "A.TCX"):
            with self.subTest(name=name):
                self.assertTrue(h.is_activity_file(name))
        self.assertFalse(h.is_activity_file("TOKEN"))
        self.assertFalse(h.is_activity_file(
            "https://example.com/segments/1/compare/TOKEN"))

    def test_gpx_route(self):
        route = h.load_activity(str(RIDE_A))
        self.assertEqual(route.name, "ride_a")
        self.assertEqual(route.sport, "cycling")
        self.assertGreater(route.dist[-1], 4000)
        self.assertEqual(len(route.lat), len(route.dist))
        self.assertIsNotNone(route.ele)
        self.assertIsNotNone(route.hr)

    @unittest.skipIf(h.g.fitparse is None, "fitparse is not installed")
    def test_fit_route(self):
        route = h.load_activity(str(DEMO_FIT))
        self.assertEqual(route.name, "demo")
        self.assertEqual(route.sport, "cycling")
        self.assertGreater(route.dist[-1], 4000)
        self.assertIsNotNone(route.hr)
        self.assertIsNotNone(route.ele)

    @unittest.skipIf(h.g.fitparse is None, "fitparse is not installed")
    def test_real_fit_routes(self):
        first = h.load_activity(str(FIT_2025))
        second = h.load_activity(str(FIT_2026))
        self.assertEqual(first.name, "2025-09-13_20373014192")
        self.assertEqual(second.name, "2026-09-12_24334158539")
        self.assertEqual(first.sport, "running")
        self.assertAlmostEqual(first.dist[-1], 10217.6, delta=5.0)
        self.assertAlmostEqual(second.dist[-1], 10280.5, delta=5.0)
        self.assertAlmostEqual(first.time[-1], 2325.0, delta=2.0)
        self.assertAlmostEqual(second.time[-1], 2242.0, delta=2.0)
        for route in (first, second):
            self.assertIsNotNone(route.ele)
            self.assertIsNotNone(route.hr)
            self.assertIsNotNone(route.power)
            self.assertEqual(len(route.lat), len(route.dist))

    def test_tcx_route(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.tcx"
            write_tcx(path)
            route = h.load_activity(str(path))
            self.assertEqual(route.name, "a")
            self.assertEqual(route.sport, "running")
            self.assertAlmostEqual(route.dist[-1], 380.0, delta=5.0)
            self.assertIsNotNone(route.hr)
            self.assertIsNotNone(route.power)
            self.assertIsNotNone(route.ele)

    def test_missing_file(self):
        with self.assertRaises(ValueError):
            h.load_activity(str(ROOT / "examples" / "no-such.gpx"))

    def test_unsupported_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes.txt"
            path.write_text("hello")
            with self.assertRaises(ValueError):
                h.load_activity(str(path))

    def test_tcx_without_points(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "empty.tcx"
            path.write_text("<TrainingCenterDatabase/>")
            with self.assertRaises(SystemExit):
                h.load_activity(str(path))


class RouteMatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.me = h.load_activity(str(RIDE_A))
        cls.rival = h.load_activity(str(RIDE_B))

    def test_example_files_match(self):
        match = h.find_common_portion(self.me, self.rival)
        self.assertIsNotNone(match)
        self.assertGreater(match.length_m, 3000)
        self.assertLess(match.length_m, 4000)
        self.assertGreater(match.me_start_m, 500)
        self.assertLess(match.me_end_m, self.me.dist[-1])

    def test_reversed_route_has_no_match(self):
        rival = self.rival
        reversed_route = h.Route(
            name="reversed",
            time=rival.time[-1] - rival.time[::-1],
            dist=rival.dist[-1] - rival.dist[::-1],
            lat=rival.lat[::-1],
            lon=rival.lon[::-1],
            ele=rival.ele[::-1] if rival.ele is not None else None,
            hr=rival.hr[::-1] if rival.hr is not None else None,
            power=rival.power[::-1] if rival.power is not None else None,
        )
        self.assertIsNone(h.find_common_portion(self.me, reversed_route))

    def test_far_route_has_no_match(self):
        far = replace(self.rival, lat=self.rival.lat + 0.05)
        self.assertIsNone(h.find_common_portion(self.me, far))

    def test_minimum_length(self):
        self.assertIsNone(h.find_common_portion(
            self.me, self.rival, min_length=5000))

    def test_tolerance(self):
        far = replace(self.rival, lat=self.rival.lat + 0.0005)
        self.assertIsNone(h.find_common_portion(
            self.me, far, tolerance=30))
        match = h.find_common_portion(self.me, far, tolerance=80)
        self.assertIsNotNone(match)
        self.assertGreater(match.length_m, 2000)

    @unittest.skipIf(h.g.fitparse is None, "fitparse is not installed")
    def test_fit_loop_matches_itself(self):
        route = h.load_activity(str(DEMO_FIT))
        match = h.find_common_portion(route, route)
        self.assertIsNotNone(match)
        self.assertGreater(match.length_m, 4000)

    @unittest.skipIf(h.g.fitparse is None, "fitparse is not installed")
    def test_real_fit_pair_matches(self):
        me = h.load_activity(str(FIT_2025))
        rival = h.load_activity(str(FIT_2026))
        match = h.find_common_portion(me, rival)
        self.assertIsNotNone(match)
        self.assertAlmostEqual(match.length_m, 10217.6, delta=5.0)
        self.assertAlmostEqual(match.me_start_m, 0.0, delta=5.0)
        self.assertAlmostEqual(match.rival_start_m, 0.0, delta=5.0)

    def test_repeated_lap_matches_all_laps(self):
        route = make_loop_route("loop")
        rival = make_loop_route("rival", shift_m=4.0)
        match = h.find_common_portion(route, rival)
        self.assertIsNotNone(match)
        self.assertGreater(match.length_m, 9500)
        self.assertLess(match.me_start_m, 50)
        self.assertGreater(match.me_end_m, 9950)


class FileRaceTests(unittest.TestCase):
    def make_args(self):
        return make_args(label_me="YOU", label_rival="THEM")

    def test_race(self):
        race, info = h.build_file_race(str(RIDE_A), str(RIDE_B),
                                       self.make_args())
        self.assertEqual(race.profile.name, "ride_a vs ride_b")
        self.assertEqual(race.sport, "cycling")
        self.assertEqual(h.choose_stat_mode(race, None), "speed")
        self.assertEqual(h.choose_stat_mode(race, "pace"), "pace")
        self.assertEqual(race.me.name, "ride_a")
        self.assertEqual(race.rival.name, "ride_b")
        self.assertEqual(race.me.label, "YOU")
        self.assertEqual(race.rival.label, "THEM")
        self.assertGreater(race.length_m, 3000)
        self.assertAlmostEqual(race.me.p[-1], 1.0)
        self.assertAlmostEqual(race.rival.p[-1], 1.0)
        self.assertEqual(len(race.me.t), len(race.rival.t))
        self.assertTrue(race.profile.elevation_m)
        self.assertGreater(race.me.elapsed, race.rival.elapsed)
        self.assertGreater(info["me_start_m"], 500)
        self.assertAlmostEqual(info["length_m"], race.length_m)

    def test_render(self):
        args = self.make_args()
        race, info = h.build_file_race(str(RIDE_A), str(RIDE_B), args)
        args.width, args.height = 640, 360
        args.outline_width = 1
        args.stat_mode = h.choose_stat_mode(race, None)
        self.assertEqual(args.stat_mode, "speed")
        layout = h.build_layout(args, True,
                                bool(race.profile.elevation_m))
        renderer = h.FrameRenderer(race, args, layout)
        self.assertIn("km/h", renderer._main_value(race.me, 0.5))
        image = renderer.render_image(120)
        self.assertEqual(image.size, (640, 360))
        self.assertEqual(image.mode, "RGBA")

    def test_no_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "a.tcx"
            second = Path(tmp) / "b.tcx"
            write_tcx(first, offset=0.0)
            write_tcx(second, offset=0.01)
            with self.assertRaises(ValueError):
                h.build_file_race(str(first), str(second), self.make_args())

    @unittest.skipIf(h.g.fitparse is None, "fitparse is not installed")
    def test_real_fit_race(self):
        race, info = h.build_file_race(str(FIT_2025), str(FIT_2026),
                                       make_args())
        self.assertEqual(len(race.tracks), 2)
        self.assertEqual(race.sport, "running")
        self.assertEqual(h.choose_stat_mode(race, None), "pace")
        self.assertEqual(
            race.profile.name,
            "2025-09-13_20373014192 vs 2026-09-12_24334158539")
        self.assertAlmostEqual(race.length_m, 10217.6, delta=5.0)
        self.assertAlmostEqual(race.me.elapsed, 2325.0, delta=2.0)
        self.assertAlmostEqual(race.rival.elapsed, 2230.0, delta=2.0)
        self.assertGreater(race.me.elapsed, race.rival.elapsed)
        self.assertAlmostEqual(info["length_m"], race.length_m)
        self.assertEqual(len(info["tracks"]), 2)
        self.assertTrue(race.profile.elevation_m)

    @unittest.skipIf(h.g.fitparse is None, "fitparse is not installed")
    def test_real_fit_render(self):
        race, _ = h.build_file_race(str(FIT_2025), str(FIT_2026),
                                    make_args())
        args = make_args(width=640, height=360, outline_width=1,
                         stat_mode="pace")
        layout = h.build_layout(args, True, True, labels=["ME", "THEM"],
                                track_count=len(race.tracks))
        renderer = h.FrameRenderer(race, args, layout)
        image = renderer.render_image(2325)
        self.assertEqual(image.size, (640, 360))
        self.assertEqual(image.mode, "RGBA")


class MultiAthleteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.paths = []
        for name, distance, speed in (("me", 380.0, 5.0),
                                      ("anna", 480.0, 4.5),
                                      ("bob", 430.0, 4.0),
                                      ("cara", 460.0, 4.8)):
            path = self.root / f"{name}.tcx"
            write_tcx(path, distance_m=distance, speed=speed)
            self.paths.append(path)

    def build(self, **overrides):
        args = make_args(**overrides)
        with quiet():
            race, info = h.build_file_race(
                str(self.paths[0]), [str(path) for path in self.paths[1:]],
                args)
        return race, info, args

    def test_default_labels(self):
        race, _, _ = self.build()
        self.assertEqual(len(race.tracks), 4)
        self.assertEqual([track.label for track in race.tracks],
                         ["ME", "COMP1", "COMP2", "COMP3"])
        self.assertEqual([track.name for track in race.tracks],
                         ["me", "anna", "bob", "cara"])

    def test_individual_names(self):
        race, _, _ = self.build(
            name_me="Markus", name_comp1="Anna",
            name_comp2="Bob", name_comp3="Cara")
        self.assertEqual([track.name for track in race.tracks],
                         ["Markus", "Anna", "Bob", "Cara"])
        self.assertEqual([track.label for track in race.tracks],
                         ["MARKUS", "ANNA", "BOB", "CARA"])
        self.assertEqual(race.profile.name, "Markus vs Anna vs Bob vs Cara")

    def test_label_wins_over_the_name(self):
        race, _, _ = self.build(name_comp2="Robert", label_comp2="ROB")
        self.assertEqual(race.tracks[2].name, "Robert")
        self.assertEqual(race.tracks[2].label, "ROB")

    def test_track_colours(self):
        race, _, _ = self.build()
        self.assertEqual([track.color for track in race.tracks],
                         [h.ME_COLOR, h.RIVAL_COLOR,
                          h.COMP2_COLOR, h.COMP3_COLOR])

    def test_four_lane_bar(self):
        race, _, args = self.build(background="grey")
        args.width, args.height = 640, 360
        args.outline_width = 1
        args.stat_mode = "pace"
        layout = h.build_layout(
            args, True, bool(race.profile.elevation_m),
            labels=[track.label for track in race.tracks],
            track_count=len(race.tracks))
        renderer = h.FrameRenderer(race, args, layout)
        image = renderer.render_image(38)
        column = {image.getpixel((5, y))
                  for y in range(layout.bar_thickness)}
        for track in race.tracks:
            self.assertIn(track.color, column)

    def test_card_grows_with_more_tracks(self):
        args = make_args(width=640, height=360)
        two = h.build_layout(args, False, False, track_count=2)
        four = h.build_layout(args, False, False, track_count=4)
        self.assertGreater(four.metrics.height, two.metrics.height)

    def test_table_columns(self):
        labels = ["ME", "ANNA", "BOB", "CARA"]
        args = make_args(width=1280, height=720, stat_mode="pace")
        layout = h.build_layout(args, False, False, labels=labels,
                                track_count=4)
        metrics = layout.metrics
        for name in ("pill_w", "value_w", "gap_w"):
            with self.subTest(name=name):
                self.assertGreater(getattr(metrics, name), 0)
        self.assertGreater(metrics.header_h, 0)
        self.assertEqual(metrics.dist_w, 0)

    def test_distance_column_when_progress_is_hidden(self):
        labels = ["ME", "ANNA", "BOB", "CARA"]
        args = make_args(width=1280, height=720, stat_mode="pace",
                         no_progress=True)
        layout = h.build_layout(args, False, False, labels=labels,
                                track_count=4)
        self.assertGreater(layout.metrics.dist_w, 0)

    def test_gap_column_values(self):
        race, _, _ = self.build()
        state = race.state_at(race.duration)
        self.assertAlmostEqual(state.gaps_to_leader[0], 0.0)
        self.assertGreater(state.gaps_to_leader[1], 0.0)
        self.assertGreater(state.gaps_to_leader[2],
                           state.gaps_to_leader[1])
        self.assertGreater(state.gaps_to_leader[3], 0.0)

    def test_gap_column_render(self):
        race, _, args = self.build(background="grey")
        args.width, args.height = 640, 360
        args.outline_width = 1
        args.stat_mode = "pace"
        layout = h.build_layout(
            args, False, False,
            labels=[track.label for track in race.tracks],
            track_count=len(race.tracks))
        renderer = h.FrameRenderer(race, args, layout)
        image = renderer.render_image(38)
        x, y, w, height = layout.card
        pixels = np.asarray(image.crop((x, y, x + w, y + height)))
        self.assertTrue(np.any(np.all(pixels == (255, 90, 90, 255), axis=-1)))
        self.assertTrue(np.any(np.all(pixels == (80, 220, 110, 255), axis=-1)))

    def test_four_file_dump(self):
        argv = [str(self.paths[0]), "--name-comp1", "Anna"]
        argv += [str(path) for path in self.paths[1:]]
        argv += ["--dump"]
        code, out, err = run_main(argv)
        self.assertEqual(code, 0)
        payload = json.loads(out[out.index("{"):])
        self.assertEqual(len(payload["competitors"]), 3)
        self.assertEqual(payload["competitors"][0]["name"], "Anna")
        self.assertEqual(payload["rival"]["label"], "ANNA")
        self.assertEqual(len(payload["overlap"]["tracks"]), 4)

    def test_too_many_files(self):
        argv = [str(self.paths[0])] * 5 + [
            "--dump",
        ]
        code, out, err = run_main(argv)
        self.assertIn("Give two to 4 activity files", str(code))


class StatModeTests(unittest.TestCase):
    def test_average_speed_fallback(self):
        fast = make_race_pair(me_time=100.0, rival_time=110.0)
        slow = make_race_pair(me_time=300.0, rival_time=310.0)
        self.assertIsNone(fast.sport)
        self.assertEqual(h.choose_stat_mode(fast, None), "speed")
        self.assertEqual(h.choose_stat_mode(slow, None), "pace")

    def test_explicit_mode_wins(self):
        race = make_race_pair()
        self.assertEqual(h.choose_stat_mode(race, "pace"), "pace")
        self.assertEqual(h.choose_stat_mode(race, "speed"), "speed")

    def test_running_file_uses_pace(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "a.tcx"
            second = Path(tmp) / "b.tcx"
            write_tcx(first, distance_m=380.0)
            write_tcx(second, distance_m=480.0)
            race, info = h.build_file_race(str(first), str(second),
                                           make_args())
        self.assertEqual(race.sport, "running")
        self.assertEqual(h.choose_stat_mode(race, None), "pace")


class CommandLineTests(unittest.TestCase):
    def test_defaults(self):
        args = h.build_parser().parse_args([])
        self.assertIsNone(args.target)
        self.assertEqual(args.files, [])
        self.assertIsNone(args.codec)
        self.assertEqual(args.match_tolerance, 30.0)
        self.assertEqual(args.min_match, 200.0)
        self.assertEqual(args.background, "transparent")
        self.assertEqual(args.fps, 30)
        self.assertEqual(args.speed, 1.0)
        self.assertEqual(args.units, "metric")
        self.assertIsNone(args.label_me)
        self.assertIsNone(args.label_rival)
        self.assertIsNone(args.name_comp1)
        self.assertFalse(args.dump)

    def test_version(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as ctx:
                h.build_parser().parse_args(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn(h.__version__, out.getvalue())

    def test_match_options(self):
        args = h.build_parser().parse_args([
            "--match-tolerance", "50", "--min-match", "500"])
        self.assertEqual(args.match_tolerance, 50.0)
        self.assertEqual(args.min_match, 500.0)

    def test_bad_choice(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as ctx:
                h.build_parser().parse_args(["--codec", "vp8"])
        self.assertEqual(ctx.exception.code, 2)

    def test_encode_speed(self):
        args = h.build_parser().parse_args([])
        self.assertEqual(args.encode_speed, "balanced")
        args = h.build_parser().parse_args(["--encode-speed", "fast"])
        self.assertEqual(args.encode_speed, "fast")

    def test_encode_speed_args_for_webm(self):
        options = h._encode_speed_args("webm", "best")
        self.assertIn("-deadline", options)
        self.assertIn("good", options)
        self.assertIn("-cpu-used", options)
        self.assertIn("0", options)

    def test_encode_speed_args_skip_other_codecs(self):
        self.assertEqual(h._encode_speed_args("h264", "fast"), [])
        self.assertEqual(h._encode_speed_args("hevc", "fast"), [])

    def test_resolve_size_presets(self):
        cases = {
            "16:9": (1920, 1080),
            "9:16": (1080, 1920),
            "1:1": (1080, 1080),
        }
        for aspect, size in cases.items():
            with self.subTest(aspect=aspect):
                args = make_args(aspect=aspect, width=None, height=None)
                h.resolve_size(args)
                self.assertEqual((args.width, args.height), size)

    def test_resolve_size_from_one_side(self):
        args = make_args(aspect="16:9", width=800, height=None)
        h.resolve_size(args)
        self.assertEqual((args.width, args.height), (800, 450))
        args = make_args(aspect="9:16", width=None, height=800)
        h.resolve_size(args)
        self.assertEqual((args.width, args.height), (450, 800))

    def test_resolve_size_keeps_both_sides(self):
        args = make_args(width=640, height=360)
        h.resolve_size(args)
        self.assertEqual((args.width, args.height), (640, 360))

    def test_resolve_output_uses_the_codec_suffix(self):
        args = make_args(output=None)
        self.assertEqual(h.resolve_output(args, "h264", "clip"),
                         Path("clip.mp4"))
        self.assertEqual(h.resolve_output(args, "webm", "clip"),
                         Path("clip.webm"))

    def test_resolve_output_adds_a_missing_suffix(self):
        args = make_args(output="/tmp/clip")
        self.assertEqual(h.resolve_output(args, "h264", "clip"),
                         Path("/tmp/clip.mp4"))

    def test_resolve_output_keeps_a_matching_suffix(self):
        args = make_args(output="/tmp/clip.MP4")
        self.assertEqual(h.resolve_output(args, "h264", "clip"),
                         Path("/tmp/clip.MP4"))

    def test_resolve_output_rejects_a_mismatch(self):
        args = make_args(output="/tmp/clip.webm")
        with self.assertRaises(SystemExit) as ctx:
            h.resolve_output(args, "h264", "clip")
        self.assertIn("--codec h264", str(ctx.exception))
        self.assertIn(".mp4", str(ctx.exception))


class PipelineTests(unittest.TestCase):
    def test_validate_args_accepts_valid_values(self):
        h.validate_args(make_args())

    def test_validate_args_rejects_bad_speed(self):
        with self.assertRaises(SystemExit) as ctx:
            h.validate_args(make_args(speed=0))
        self.assertIn("--speed", str(ctx.exception))

    def test_configure_style_sets_default_colours(self):
        args = make_args(accent_color=None, rival_color=None,
                         comp2_color=None, comp3_color=None,
                         text_color=None)
        h.configure_style(args)
        self.assertEqual(args.accent_color, h.ME_COLOR)
        self.assertEqual(args.rival_color, h.RIVAL_COLOR)
        self.assertEqual(args.comp2_color, h.COMP2_COLOR)
        self.assertEqual(args.comp3_color, h.COMP3_COLOR)
        self.assertEqual(args.text_color, h.g.DEFAULT_TEXT)

    def test_configure_style_uses_black_text_on_white(self):
        args = make_args(accent_color=None, rival_color=None,
                         comp2_color=None, comp3_color=None,
                         text_color=None, background="white")
        h.configure_style(args)
        self.assertEqual(args.text_color, (0, 0, 0, 255))

    def test_file_output_bases_for_two_tracks(self):
        race, _ = make_race()
        base, preview = h.file_output_bases(race)
        self.assertEqual(base, "h2h_effort_me_vs_effort_comp1")
        self.assertEqual(preview, "h2h_effort_me_vs_effort_comp1_preview")

    def test_file_output_bases_for_four_tracks(self):
        race = make_multi_race((100.0, 110.0, 120.0, 130.0))
        base, preview = h.file_output_bases(race)
        self.assertEqual(base, "h2h_effort_me_vs_effort_comp1_and_2_more")
        self.assertEqual(preview, f"{base}_preview")


class MainTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def base_argv(self):
        return [str(RIDE_A), str(RIDE_B)]

    def test_missing_target(self):
        code, out, err = run_main([])
        self.assertIn("Give two to four activity files", str(code))

    def test_bad_speed(self):
        code, out, err = run_main(
            self.base_argv() + ["--speed", "0"])
        self.assertIn("--speed must be greater than 0", str(code))

    def test_bad_clip_length(self):
        code, out, err = run_main(
            self.base_argv() + ["--clip-length", "0"])
        self.assertIn("--clip-length must be greater than 0", str(code))

    def test_bad_match_tolerance(self):
        code, out, err = run_main([
            str(RIDE_A), str(RIDE_B), "--match-tolerance", "0",
        ])
        self.assertIn("--match-tolerance must be greater than 0", str(code))

    def test_bad_min_match(self):
        code, out, err = run_main([
            str(RIDE_A), str(RIDE_B), "--min-match", "0",
        ])
        self.assertIn("--min-match must be greater than 0", str(code))

    def test_bad_width(self):
        code, out, err = run_main(self.base_argv() + ["--width", "0"])
        self.assertIn("--width must be greater than 0", str(code))

    def test_bad_height(self):
        code, out, err = run_main(self.base_argv() + ["--height", "-1"])
        self.assertIn("--height must be greater than 0", str(code))

    def test_bad_font_size(self):
        code, out, err = run_main(self.base_argv() + ["--font-size", "0"])
        self.assertIn("--font-size must be greater than 0", str(code))

    def test_bad_map_size(self):
        code, out, err = run_main(self.base_argv() + ["--map-size", "0"])
        self.assertIn("--map-size must be greater than 0", str(code))

    def test_bad_outline_width(self):
        code, out, err = run_main(self.base_argv() + ["--outline-width", "-1"])
        self.assertIn("--outline-width must be 0 or more", str(code))

    def test_output_extension_must_match_the_codec(self):
        output = self.root / "clip.webm"
        code, out, err = run_main(self.base_argv() + [
            "--background", "black", "--codec", "h264",
            "--output", str(output),
        ])
        self.assertIn("--codec h264", str(code))
        self.assertFalse(output.exists())

    def test_h264_cannot_store_alpha(self):
        output = self.root / "demo.mp4"
        with self.assertRaises(SystemExit) as ctx:
            h.encode_video(None, output, "h264", "transparent",
                           5, 1.0, 1.0, 0.0)
        self.assertIn("cannot store alpha", str(ctx.exception))

    def test_file_dump(self):
        code, out, err = run_main([
            str(RIDE_A), str(RIDE_B), "--dump",
        ])
        self.assertEqual(code, 0)
        self.assertIn('"mode": "files"', out)
        self.assertIn('"segment": "ride_a vs ride_b"', out)
        self.assertIn('"sport": "cycling"', out)
        self.assertIn('"overlap"', out)
        self.assertIn('"length_m"', out)

    def test_file_preview(self):
        output = self.root / "files-preview.png"
        code, out, err = run_main([
            str(RIDE_A), str(RIDE_B),
            "--preview", "120", "--preview-out", str(output),
            "--width", "640", "--height", "360",
        ])
        self.assertEqual(code, 0)
        self.assertTrue(output.read_bytes().startswith(PNG_MAGIC))

    def test_file_preview_default_name(self):
        previous = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, previous)
        code, out, err = run_main([
            str(RIDE_A), str(RIDE_B),
            "--preview", "120", "--width", "320", "--height", "180",
        ])
        self.assertEqual(code, 0)
        self.assertTrue(
            (self.root / "h2h_ride_a_vs_ride_b_preview.png").exists())

    @unittest.skipUnless(HAS_X264, "FFmpeg with libx264 is not installed")
    def test_file_video_h264(self):
        output = self.root / "files.mp4"
        code, out, err = run_main([
            str(RIDE_A), str(RIDE_B),
            "--background", "black", "--codec", "h264",
            "--width", "320", "--height", "180", "--fps", "5",
            "--clip-length", "1", "--output", str(output),
        ])
        self.assertEqual(code, 0)
        self.assertTrue(output.exists())
        self.assertGreater(output.stat().st_size, 1000)

    def test_one_file_needs_a_second(self):
        code, out, err = run_main([str(RIDE_A)])
        self.assertIn("Give a second activity file", str(code))

    def test_tcx_pair(self):
        first = self.root / "a.tcx"
        second = self.root / "b.tcx"
        write_tcx(first, distance_m=380.0)
        write_tcx(second, distance_m=480.0)
        code, out, err = run_main([
            str(first), str(second), "--dump",
        ])
        self.assertEqual(code, 0)
        self.assertIn('"mode": "files"', out)
        self.assertIn('"sport": "running"', out)
        self.assertIn('"length_m": 380', out)

    @unittest.skipIf(h.g.fitparse is None, "fitparse is not installed")
    def test_fit_pair(self):
        code, out, err = run_main([
            str(DEMO_FIT), str(DEMO_FIT), "--dump",
        ])
        self.assertEqual(code, 0)
        self.assertIn('"mode": "files"', out)
        self.assertIn('"length_m": 4380', out)




if __name__ == "__main__":
    unittest.main()
