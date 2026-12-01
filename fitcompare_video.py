#!/usr/bin/env python3
"""
Fitcompare Video
----------------
Makes a video overlay from two to four activity files on the same course. The
overlay shows live pace or speed, the gap, a mini-map, an elevation profile,
and a progress bar with one lane for each athlete. Only the covered part of the
bar is filled. The gap table shows the time of each athlete behind the leader.

The script finds the longest common part of the routes and renders only that
part. The routes must go in the same direction. The first file is "me". The
other files are the competitors.

The input is FIT, GPX, or TCX. The script does not use the network.

The default output is a transparent VP9 WebM file with alpha. For an MP4,
choose an opaque background: "--background black --codec h264".

Dependencies:
    pip install pillow numpy gpxpy fitparse
    gpx_overlay.py               # in this folder, or in ~/bin

FFmpeg with libx264 is required. HEVC alpha needs libx265 and prores_ks.
VP9 alpha needs libvpx-vp9.

Usage:
    python fitcompare_video.py ride.fit chase.fit
    python fitcompare_video.py me.gpx anna.gpx bob.gpx cara.gpx
    python fitcompare_video.py me.fit anna.fit bob.fit \
        --name-comp1 Anna --name-comp2 Bob
    python fitcompare_video.py ride.gpx chase.gpx --match-tolerance 50
    python fitcompare_video.py me.tcx rival.tcx --dump

The script uses gpx_overlay as a library for fonts, colours, number formats,
the mini-map geometry, the elevation profile, and the FIT, GPX, and TCX
parsing.

Options:
    TARGET           The first activity file (FIT, GPX, or TCX)
    COMPARE          One to three more activity files
    --match-tolerance  Largest gap between two points of a match (30 m)
    --min-match      Shortest common portion to accept (200 m)
    --output         Output filename (default: h2h_<a>_vs_<b>.<ext>)
    --codec          {h264,hevc,webm} (default: webm for transparent,
                     h264 for an opaque background)
    --encode-speed   {best,balanced,fast} VP9 speed (default: balanced)
    --resolution     {fullhd,4k} Output size (default: fullhd)
    --aspect         {16:9,9:16,1:1} Canvas shape (default: 16:9)
    --width          Video width in pixels
    --height         Video height in pixels
    --fps            Frames per second (default: 30)
    --speed          Playback speed multiplier (default: 1.0)
    --clip-length    Render only the first N seconds of the video
    --preview        Write one PNG frame at this race time (s)
    --preview-out    Preview PNG path
    --pre-roll       Seconds before the start (default: 1.0)
    --hold           Seconds after the finish (default: 3.0)
    --units          {metric,imperial} (default: metric)
    --stat-mode      {pace,speed} (default: from the sport)
    --overlay-side   {left,right} Edge for all overlays (default: left)
    --card-side      Edge for the compare card only
    --map-side       Edge for the mini-map only
    --graph-side     Edge for the profile only
    --map-size       Mini-map side length in pixels
    --graph-width    Profile width in pixels
    --graph-height   Profile height in pixels
    --show-name      Show the route name
    --position       {top,bottom,left,right} Progress bar edge (default: top)
    --no-map         Hide the mini-map
    --no-graph       Hide the elevation profile
    --no-progress    Hide the progress bar
    --label-me       Pill text for you (default: ME, or your name)
    --label-rival    Pill text for competitor 1 (default: COMP1, or the name)
    --label-comp2    Pill text for competitor 2 (default: COMP2, or the name)
    --label-comp3    Pill text for competitor 3 (default: COMP3, or the name)
    --name-me        Your name for the summary and dump
    --name-comp1     Name for competitor 1
    --name-comp2     Name for competitor 2
    --name-comp3     Name for competitor 3
    --font           Path to a TrueType font file
    --font-size      Base font size in pixels
    --outline-width  Text outline thickness (default: 2)
    --accent-color   Your colour as R,G,B
    --rival-color    Competitor 1 colour as R,G,B
    --comp2-color    Competitor 2 colour as R,G,B
    --comp3-color    Competitor 3 colour as R,G,B
    --text-color     Text colour as R,G,B
    --background     {transparent,greenscreen,green,grey,gray,black,
                      white,blue}
    --dump           Print the parsed summary and exit
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

__version__ = "1.5.0"

_HERE = Path(__file__).resolve().parent
for _folder in (_HERE, Path.home() / "bin"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

try:
    import numpy as np
    from PIL import Image, ImageDraw
except ImportError:
    sys.exit("❌  Missing dependency: pip install pillow numpy")

try:
    import gpx_overlay as g
except SystemExit:
    raise
except Exception as exc:  # pragma: no cover - import-time guard
    sys.exit(f"❌  Cannot import gpx_overlay from {_HERE}: {exc}")

@dataclass
class SegmentProfile:
    """The course of one track, as the video needs it."""

    name: str
    segment_id: int | None
    lat: list
    lon: list
    distance_m: list
    elevation_m: list

    @property
    def length_m(self) -> float:
        return max(0.0, self.distance_m[-1] - self.distance_m[0]) \
            if self.distance_m else 0.0

    @property
    def ascent_m(self) -> float:
        return sum(max(0.0, self.elevation_m[i + 1] - self.elevation_m[i])
                   for i in range(len(self.elevation_m) - 1))

    @property
    def descent_m(self) -> float:
        return sum(max(0.0, self.elevation_m[i] - self.elevation_m[i + 1])
                   for i in range(len(self.elevation_m) - 1))

    @property
    def net_gain_m(self) -> float:
        if len(self.elevation_m) < 2:
            return 0.0
        return self.elevation_m[-1] - self.elevation_m[0]

    @property
    def grade_pct(self) -> float:
        if self.length_m <= 0 or len(self.elevation_m) < 2:
            return 0.0
        return (self.elevation_m[-1] - self.elevation_m[0]) / self.length_m * 100

    def elevation_at(self, frac: float) -> float:
        if not self.elevation_m:
            return 0.0
        count = len(self.elevation_m)
        position = max(0.0, min(1.0, frac)) * (count - 1)
        low = int(position)
        high = min(count - 1, low + 1)
        share = position - low
        return self.elevation_m[low] + (
            self.elevation_m[high] - self.elevation_m[low]
        ) * share


@dataclass
class RosterEntry:
    """One track in the race."""

    effort_id: int
    athlete_id: int | None
    name: str
    elapsed_s: float
    avg_hr: float | None
    avg_watts: float | None
    date: str
    has_watts: bool

# ============================================================
# Constants
# ============================================================

ACTIVITY_SUFFIXES = {".gpx", ".fit", ".tcx"}
MAX_ACTIVITY_FILES = 4          # One "me" and up to three competitors.
MATCH_TOLERANCE_M = 30.0        # Largest gap between two points on a match.
MATCH_MIN_M = 200.0             # Shortest common portion to accept.
MATCH_MAX_GAP = 3               # Samples to bridge inside a match.
RESAMPLE_POINTS = 1500          # Limit for the resampled race track.

ME_COLOR = g.DEFAULT_ACCENT              # A warm orange for "me"
RIVAL_COLOR = (64, 156, 255, 255)        # Blue, the first competitor
COMP2_COLOR = (60, 200, 120, 255)        # Green, the second competitor
COMP3_COLOR = (190, 120, 255, 255)       # Purple, the third competitor
MUTED_COLOR = (190, 190, 190, 255)
LINE_COLOR = (255, 255, 255, 70)

RESOLUTIONS = {"fullhd": (1920, 1080), "4k": (3840, 2160)}
ASPECTS = {"16:9": (16, 9), "9:16": (9, 16), "1:1": (1, 1)}

# VP9 speed levels: (deadline, cpu-used). A higher cpu-used value makes the
# encoder faster and the file larger. The best level is the slowest.
ENCODE_SPEEDS = {
    "best": ("good", "0"),
    "balanced": ("realtime", "4"),
    "fast": ("realtime", "5"),
}
ENCODE_THREADS = 8              # More threads only add sync costs to VP9.


# ============================================================
# Small helpers
# ============================================================

def fmt_clock(seconds) -> str:
    """Format a race time with tenths: 2:10.4 or 1:02:10.4."""
    try:
        value = float(seconds)
    except (TypeError, ValueError):
        return "--"
    # Round to whole tenths first. A direct float format can show 0:60.0.
    tenths = int(round(max(0.0, value) * 10.0))
    hours, rest = divmod(tenths, 36000)
    minutes, rest = divmod(rest, 600)
    if hours:
        return f"{hours}:{minutes:02d}:{rest / 10.0:04.1f}"
    return f"{minutes}:{rest / 10.0:04.1f}"


def fmt_metres(metres: float, units: str = "metric") -> str:
    """Format a covered distance for the live card."""
    if units == "imperial":
        feet = max(0.0, metres) / 0.3048
        if feet < 1000:
            return f"{feet:.0f} ft"
        return f"{feet / 5280.0:.2f} mi"
    if metres < 1000:
        return f"{metres:.0f} m"
    return f"{metres / 1000.0:.2f} km"


def fmt_short_time(seconds) -> str:
    """Format a time without tenths for a cache summary."""
    total = int(round(max(0.0, float(seconds))))
    minutes, sec = divmod(total, 60)
    if minutes >= 60:
        hours, minutes = divmod(minutes, 60)
        return f"{hours}:{minutes:02d}:{sec:02d}"
    return f"{minutes}:{sec:02d}"


def slugify(text: str) -> str:
    value = re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_").lower()
    return value or "segment"


def parse_colour(value: str) -> tuple:
    try:
        r, gr, b = [int(v.strip()) for v in value.split(",")]
        if not all(0 <= c <= 255 for c in (r, gr, b)):
            raise ValueError
        return (r, gr, b, 255)
    except Exception:
        sys.exit(f"❌  Colour must be R,G,B integers: {value}")




# ============================================================
# Tracks
# ============================================================

@dataclass
class Track:
    label: str
    name: str
    color: tuple
    effort_id: int
    t: np.ndarray
    p: np.ndarray
    dist: np.ndarray
    lat: np.ndarray
    lon: np.ndarray
    speed: np.ndarray
    hr: np.ndarray | None = None
    power: np.ndarray | None = None
    avg_hr: float | None = None
    avg_watts: float | None = None

    @property
    def elapsed(self) -> float:
        return float(self.t[-1])

    def _unique(self):
        keep = np.concatenate(([True], np.diff(self.p) > 1e-9))
        return self.p[keep], self.t[keep]

    def progress_at(self, seconds: float) -> float:
        return float(np.interp(min(max(seconds, 0.0), self.elapsed),
                               self.t, self.p))

    def time_at(self, frac: float) -> float:
        p, t = self._unique()
        return float(np.interp(min(max(frac, 0.0), 1.0), p, t))

    def _sample(self, values, frac: float):
        if values is None:
            return None
        return float(np.interp(frac, self.p, values))

    def speed_at(self, frac: float) -> float:
        return self._sample(self.speed, frac) or 0.0

    def hr_at(self, frac: float):
        value = self._sample(self.hr, frac)
        return None if value is None else int(round(value))

    def power_at(self, frac: float):
        value = self._sample(self.power, frac)
        return None if value is None else int(round(value))


def build_track(streams: dict, roster: RosterEntry | None, label: str,
                color: tuple, name: str | None = None) -> Track:
    times = np.asarray(streams["time"], dtype=float)
    dist = np.asarray(streams["distance"], dtype=float)
    latlon = np.asarray(streams["latlng"], dtype=float)
    speed = np.asarray(streams.get("speed") or [], dtype=float)

    t = times - times[0]
    d = dist - dist[0]
    span = d[-1] if d[-1] > 0 else 1.0
    p = np.maximum.accumulate(np.clip(d / span, 0.0, 1.0))
    p[0] = 0.0
    p[-1] = 1.0

    if speed.size != t.size or not np.any(speed > 0):
        # Some efforts have no speed stream. Use the distance slope.
        dt = np.diff(t)
        dd = np.diff(d)
        values = np.where(dt > 0, dd / np.maximum(dt, 1e-6), 0.0)
        speed = np.concatenate(([values[0] if values.size else 0.0], values))

    if speed.size >= 5:
        # One sample per second makes the pace text jump. A short centred
        # average keeps the trend and calms the display.
        kernel = np.ones(5) / 5.0
        speed = np.convolve(np.pad(speed, 2, mode="edge"), kernel,
                            mode="valid")

    hr = streams.get("heartrate")
    hr = np.asarray(hr, dtype=float) if hr else None
    if hr is not None and hr.size != t.size:
        hr = None

    power = streams.get("power")
    power = np.asarray(power, dtype=float) if power else None
    if power is not None and power.size != t.size:
        power = None

    name = name or (roster.name if roster else f"Effort {label}")
    elapsed_note = ""
    if roster and roster.elapsed_s > 0:
        drift = abs(roster.elapsed_s - t[-1])
        if drift > 2.0:
            elapsed_note = f" (page says {roster.elapsed_s:.0f} s)"
    if elapsed_note:
        print(f"⚠️  {label}: stream ends at {t[-1]:.0f} s{elapsed_note}")

    return Track(
        label=label,
        name=name,
        color=color,
        effort_id=roster.effort_id if roster else 0,
        t=t,
        p=p,
        dist=d,
        lat=latlon[:, 0],
        lon=latlon[:, 1],
        speed=speed,
        hr=hr,
        power=power,
        avg_hr=(roster.avg_hr if roster else None),
        avg_watts=(roster.avg_watts if roster and roster.has_watts else None),
    )


# ============================================================
# Head to head model
# ============================================================

@dataclass
class RaceState:
    t: float
    progress: tuple          # One progress value for each track, me first.
    gaps_to_leader: tuple    # Seconds behind the leader, one per track.
    final: bool

    @property
    def p_me(self) -> float:
        return self.progress[0]

    @property
    def p_rival(self) -> float:
        return self.progress[1] if len(self.progress) > 1 else self.progress[0]


class HeadToHead:
    def __init__(self, profile: SegmentProfile, me: Track,
                 rival: Track | None = None,
                 competitors: list[Track] | None = None,
                 display_length_m: float | None = None,
                 sport: str | None = None):
        if competitors is None:
            competitors = [] if rival is None else [rival]
        if not competitors:
            raise ValueError("A race needs at least one competitor.")
        self.profile = profile
        self.me = me
        self.competitors = list(competitors)
        self.tracks = [me] + self.competitors
        self.sport = sport
        self.length_m = display_length_m or profile.length_m
        if self.length_m <= 0:
            self.length_m = max(track.dist[-1] for track in self.tracks)

    @property
    def rival(self) -> Track:
        """The first competitor. Kept for the two-athlete interface."""
        return self.competitors[0]

    @property
    def duration(self) -> float:
        return max(track.elapsed for track in self.tracks)

    def _leader_index(self, progress: tuple, final: bool) -> int:
        """Return the track that is first on the course or at the line."""
        if final:
            return min(range(len(self.tracks)),
                       key=lambda index: self.tracks[index].elapsed)
        return max(range(len(self.tracks)),
                   key=lambda index: progress[index])

    def state_at(self, seconds: float) -> RaceState:
        t = min(max(seconds, 0.0), self.duration)
        progress = tuple(track.progress_at(t) for track in self.tracks)
        p_lead = max(progress)
        final = t >= self.duration
        leader = self.tracks[self._leader_index(progress, final)]
        leader_time = leader.time_at(p_lead)
        gaps = tuple(track.time_at(p_lead) - leader_time
                     for track in self.tracks)

        return RaceState(
            t=t,
            progress=progress,
            gaps_to_leader=gaps,
            final=final,
        )


# ============================================================
# Activity files
# ============================================================

def is_activity_file(value: str) -> bool:
    """Return True for a FIT, GPX, or TCX file name."""
    return Path(value).expanduser().suffix.lower() in ACTIVITY_SUFFIXES


def _optional_values(points: list, key: str):
    values = [np.nan if point.get(key) is None else float(point[key])
              for point in points]
    array = np.asarray(values, dtype=float)
    return array if np.any(np.isfinite(array)) else None


@dataclass
class Route:
    """A local activity reduced to the data the match needs."""

    name: str
    time: np.ndarray
    dist: np.ndarray
    lat: np.ndarray
    lon: np.ndarray
    ele: np.ndarray | None
    hr: np.ndarray | None
    power: np.ndarray | None
    sport: str | None = None


def _normalise_sport(value) -> str | None:
    text = str(value or "").strip().lower()
    if text in {"cycling", "bike", "biking", "ebiking", "e-biking",
                "e_biking", "ride", "virtualride"}:
        return "cycling"
    if text in {"running", "run", "trail_running", "treadmill"}:
        return "running"
    return text or None


def _route(name: str, data: list) -> Route:
    points = [point for point in data
              if point.get("lat") is not None and point.get("lon") is not None]
    if len(points) < 2:
        raise ValueError(f"{name} has no GPS track.")

    time_values = np.asarray([float(p["elapsed_s"]) for p in points])
    dist = np.asarray([float(p["distance_km"]) * 1000.0 for p in points])
    dist = np.maximum.accumulate(dist - dist[0])
    lat = np.asarray([float(p["lat"]) for p in points])
    lon = np.asarray([float(p["lon"]) for p in points])
    if dist[-1] < 1.0:
        dist = np.zeros(len(points))
        for index in range(1, len(points)):
            dist[index] = dist[index - 1] + g.haversine(
                lat[index - 1], lon[index - 1], lat[index], lon[index])

    return Route(
        name=name,
        time=time_values,
        dist=dist,
        lat=lat,
        lon=lon,
        ele=_optional_values(points, "ele_m"),
        hr=_optional_values(points, "hr"),
        power=_optional_values(points, "power"),
        sport=_normalise_sport(data[-1].get("sport")) if data else None,
    )


def load_activity(path_value: str) -> Route:
    path = Path(path_value).expanduser()
    if not path.is_file():
        raise ValueError(f"File not found: {path_value}")
    if path.suffix.lower() not in ACTIVITY_SUFFIXES:
        raise ValueError(f"Unsupported activity file: {path_value}")
    data, _, _ = g.parse_gpx(str(path))
    return _route(path.stem, data)


def _nearby_indices(me_x, me_y, rival_x, rival_y, tolerance: float):
    """Return the rival points near each me point.

    The result has one list for each me point. A list holds (index, distance
    squared) pairs, sorted by index. A match needs a rising index, so the
    caller can pick the pair that continues the current run.
    """
    cell = max(float(tolerance), 1.0)
    grid: dict = {}
    for index, (x, y) in enumerate(zip(rival_x, rival_y)):
        key = (int(np.floor(x / cell)), int(np.floor(y / cell)))
        grid.setdefault(key, []).append(index)

    limit = tolerance * tolerance
    nearby = []
    for x, y in zip(me_x, me_y):
        cell_x = int(np.floor(x / cell))
        cell_y = int(np.floor(y / cell))
        found = []
        for step_x in (-1, 0, 1):
            for step_y in (-1, 0, 1):
                for other in grid.get((cell_x + step_x,
                                       cell_y + step_y), ()):
                    distance2 = ((x - rival_x[other]) ** 2
                                 + (y - rival_y[other]) ** 2)
                    if distance2 <= limit:
                        found.append((other, distance2))
        found.sort()
        nearby.append(found)
    return nearby


def _matching_runs(nearby, step: float):
    """Split the nearby indices into runs with a rising rival index.

    The nearest rival point can lie on another part of the course, for
    example on the next lap. A run takes the rival point that is closest to
    the expected next index, but not backward. This keeps the match on the
    same part of the course.
    """
    runs = []
    index = 0
    count = len(nearby)
    while index < count:
        if not nearby[index]:
            index += 1
            continue
        start = index
        last = nearby[index][0][0]
        end = index
        gap = 0
        cursor = index + 1
        while cursor < count:
            expected = last + step
            choice = None
            for other, _ in nearby[cursor]:
                if other < last:
                    continue
                if choice is None or (abs(other - expected)
                                      < abs(choice - expected)):
                    choice = other
            if choice is None:
                gap += 1
                if gap > MATCH_MAX_GAP:
                    break
            else:
                last = choice
                end = cursor
                gap = 0
            cursor += 1
        runs.append((start, end, nearby[start][0][0], last))
        index = end + 1
    return runs


@dataclass
class RouteMatch:
    me_start: int
    me_end: int
    rival_start: int
    rival_end: int
    me_start_m: float
    me_end_m: float
    rival_start_m: float
    rival_end_m: float

    @property
    def length_m(self) -> float:
        return min(self.me_end_m - self.me_start_m,
                   self.rival_end_m - self.rival_start_m)


def find_common_portion(me: Route, rival: Route,
                        tolerance: float = MATCH_TOLERANCE_M,
                        min_length: float = MATCH_MIN_M):
    """Return the longest route part that both activities share.

    The two lines must go in the same direction. The match uses the GPS
    points and a grid lookup, so long files stay fast.
    """
    all_lat = np.concatenate((me.lat, rival.lat))
    all_lon = np.concatenate((me.lon, rival.lon))
    lat0 = float(np.mean(all_lat))
    lon0 = float(np.mean(all_lon))
    radius = g.EARTH_RADIUS_M
    me_x = np.radians(me.lon - lon0) * radius * np.cos(np.radians(lat0))
    me_y = np.radians(me.lat - lat0) * radius
    rival_x = np.radians(rival.lon - lon0) * radius * np.cos(np.radians(lat0))
    rival_y = np.radians(rival.lat - lat0) * radius
    nearby = _nearby_indices(me_x, me_y, rival_x, rival_y, tolerance)
    # One me point covers about this many rival points.
    step = len(rival_x) / max(1, len(me_x))

    best = None
    for me_start, me_end, rival_start, rival_end in _matching_runs(nearby,
                                                                   step):
        if me_end - me_start < 2 or rival_end - rival_start < 2:
            continue
        me_span = me.dist[me_end] - me.dist[me_start]
        rival_span = rival.dist[rival_end] - rival.dist[rival_start]
        if me_span < min_length or rival_span < min_length:
            continue
        score = min(me_span, rival_span)
        if best is None or score > best[0]:
            best = (score, me_start, me_end, rival_start, rival_end)

    if best is None:
        return None
    _, me_start, me_end, rival_start, rival_end = best
    return RouteMatch(
        me_start=me_start,
        me_end=me_end,
        rival_start=rival_start,
        rival_end=rival_end,
        me_start_m=float(me.dist[me_start]),
        me_end_m=float(me.dist[me_end]),
        rival_start_m=float(rival.dist[rival_start]),
        rival_end_m=float(rival.dist[rival_end]),
    )


def _interpolate(values, positions, grid):
    if values is None:
        return None
    valid = np.isfinite(values)
    if not np.any(valid):
        return None
    return np.interp(grid, positions[valid], values[valid])


def _resample(route: Route, start: int, end: int, length_m: float):
    """Put one route slice on the common distance grid."""
    count = max(2, min(RESAMPLE_POINTS,
                       int(round(length_m / 2.0)) + 1))
    grid = np.linspace(0.0, length_m, count)
    base = route.dist[start:end + 1] - route.dist[start]
    keep = np.concatenate(([True], np.diff(base) > 1e-6))
    positions = base[keep]
    if positions.size < 2 or positions[-1] <= 0.0:
        raise ValueError("The common portion has no distance.")
    times = np.interp(grid, positions,
                      route.time[start:end + 1][keep]
                      - route.time[start])
    lat = np.interp(grid, positions, route.lat[start:end + 1][keep])
    lon = np.interp(grid, positions, route.lon[start:end + 1][keep])
    ele = (_interpolate(route.ele[start:end + 1][keep], positions, grid)
           if route.ele is not None else None)
    hr = (_interpolate(route.hr[start:end + 1][keep], positions, grid)
          if route.hr is not None else None)
    power = (_interpolate(route.power[start:end + 1][keep], positions, grid)
             if route.power is not None else None)

    step_time = np.diff(times)
    step_dist = np.diff(grid)
    speed = np.where(step_time > 0,
                     step_dist / np.maximum(step_time, 1e-9), 0.0)
    speed = np.concatenate(([speed[0] if speed.size else 0.0], speed))
    streams = {
        "time": times.tolist(),
        "distance": grid.tolist(),
        "latlng": np.column_stack((lat, lon)).tolist(),
        "speed": speed.tolist(),
    }
    if hr is not None:
        streams["heartrate"] = hr.tolist()
    if power is not None:
        streams["power"] = power.tolist()
    return streams, grid, lat, lon, ele, times


def _file_roster(route: Route, times, hr, power,
                 name: str | None = None) -> RosterEntry:
    return RosterEntry(
        effort_id=0,
        athlete_id=None,
        name=name or route.name,
        elapsed_s=float(times[-1]),
        avg_hr=(float(np.nanmean(hr)) if hr is not None else None),
        avg_watts=(float(np.nanmean(power)) if power is not None else None),
        date="",
        has_watts=power is not None,
    )


def _track_label(name: str | None, label: str | None, fallback: str) -> str:
    """Return the pill text: the label, then the name, then the fallback.

    A name from the command line is cut after 12 characters. A long pill
    would make the card too wide.
    """
    if label:
        return label
    if name:
        return name.strip().upper()[:12]
    return fallback


FILE_NAMES = ("name_me", "name_comp1", "name_comp2", "name_comp3")
FILE_LABELS = ("label_me", "label_rival", "label_comp2", "label_comp3")
FILE_FALLBACKS = ("ME", "COMP1", "COMP2", "COMP3")


def _file_identity(args, routes):
    """Return the name, label, and colour for each activity file."""
    colors = [args.accent_color or ME_COLOR,
              args.rival_color or RIVAL_COLOR,
              getattr(args, "comp2_color", None) or COMP2_COLOR,
              getattr(args, "comp3_color", None) or COMP3_COLOR]
    names, labels = [], []
    for index, route in enumerate(routes):
        given_name = getattr(args, FILE_NAMES[index], None)
        names.append(given_name or route.name)
        labels.append(_track_label(
            given_name, getattr(args, FILE_LABELS[index], None),
            FILE_FALLBACKS[index]))
    return names, labels, colors[:len(routes)]


def _slice_bounds(route: Route, start_m: float, end_m: float) -> tuple:
    """Return the first and last point index between two distances."""
    first = int(np.searchsorted(route.dist, start_m, side="left"))
    last = int(np.searchsorted(route.dist, end_m, side="right")) - 1
    first = min(max(first, 0), len(route.dist) - 1)
    last = min(max(last, first), len(route.dist) - 1)
    if last - first < 1:
        raise ValueError(f"The common part of {route.name} is too short.")
    return first, last


def _common_bounds(me_route: Route, rival_routes: list, tolerance: float,
                   min_length: float) -> tuple:
    """Return the me distance range that every competitor covers."""
    matches = []
    for route in rival_routes:
        match = find_common_portion(me_route, route, tolerance, min_length)
        if match is None:
            raise ValueError(
                f"{route.name} has no common part with {me_route.name} in "
                "the same direction. Use --match-tolerance for a wider "
                "search."
            )
        matches.append(match)

    start_m = max(match.me_start_m for match in matches)
    end_m = min(match.me_end_m for match in matches)
    if end_m - start_m < min_length:
        raise ValueError(
            "The common part is shorter than the --min-match value."
        )
    return start_m, end_m, matches


def _competitor_bounds(route: Route, match: RouteMatch, start_m: float,
                       end_m: float) -> tuple:
    """Map the shared me range onto one competitor route.

    The distance offset is the same for both routes on a shared course.
    """
    rival_start = match.rival_start_m + (start_m - match.me_start_m)
    rival_end = match.rival_end_m + (end_m - match.me_end_m)
    return _slice_bounds(route, rival_start, rival_end)


def build_file_race(me_path: str, competitor_paths, args):
    """Build a head-to-head race from one to four activity files.

    The first file is "me". The other files are the competitors. The script
    keeps only the route part that every file shares.
    """
    if isinstance(competitor_paths, (str, Path)):
        competitor_paths = [competitor_paths]
    paths = [me_path, *competitor_paths]
    if len(paths) < 2:
        raise ValueError("Give a second activity file to compare.")
    if len(paths) > MAX_ACTIVITY_FILES:
        raise ValueError(
            f"Give two to {MAX_ACTIVITY_FILES} activity files.")

    routes = [load_activity(str(path)) for path in paths]
    me_route, rival_routes = routes[0], routes[1:]
    names, labels, colors = _file_identity(args, routes)

    start_m, end_m, matches = _common_bounds(
        me_route, rival_routes, args.match_tolerance, args.min_match)
    length_m = end_m - start_m
    me_start, me_end = _slice_bounds(me_route, start_m, end_m)
    me_streams, grid, me_lat, me_lon, me_ele, me_times = _resample(
        me_route, me_start, me_end, length_m)

    me = build_track(
        me_streams,
        _file_roster(me_route, me_times, me_streams.get("heartrate"),
                     me_streams.get("power"), names[0]),
        labels[0], colors[0], name=names[0])

    entries = [{
        "label": labels[0],
        "name": names[0],
        "start_m": float(me_route.dist[me_start]),
        "end_m": float(me_route.dist[me_end]),
        "total_m": float(me_route.dist[-1]),
    }]
    competitors = []
    for index, (route, match) in enumerate(zip(rival_routes, matches),
                                              start=1):
        rival_start, rival_end = _competitor_bounds(route, match, start_m,
                                                    end_m)
        streams, _, _, _, _, times = _resample(route, rival_start, rival_end,
                                               length_m)
        track = build_track(
            streams,
            _file_roster(route, times, streams.get("heartrate"),
                         streams.get("power"), names[index]),
            labels[index], colors[index], name=names[index])
        competitors.append(track)
        entries.append({
            "label": labels[index],
            "name": names[index],
            "start_m": float(route.dist[rival_start]),
            "end_m": float(route.dist[rival_end]),
            "total_m": float(route.dist[-1]),
        })

    profile = SegmentProfile(
        name=" vs ".join(names),
        segment_id=None,
        lat=me_lat.tolist(),
        lon=me_lon.tolist(),
        distance_m=grid.tolist(),
        elevation_m=me_ele.tolist() if me_ele is not None else [],
    )
    race = HeadToHead(profile, me, competitors=competitors,
                      display_length_m=length_m,
                      sport=me_route.sport or rival_routes[0].sport)
    info = {
        "length_m": length_m,
        "me_start_m": entries[0]["start_m"],
        "me_end_m": entries[0]["end_m"],
        "me_total_m": entries[0]["total_m"],
        "rival_start_m": entries[1]["start_m"],
        "rival_end_m": entries[1]["end_m"],
        "rival_total_m": entries[1]["total_m"],
        "tracks": entries,
    }
    return race, info


def print_overlap(info: dict):
    print(f"🔗  Common portion: {info['length_m'] / 1000.0:.2f} km")
    for entry in info["tracks"]:
        print(f"   {entry['label']:<6}: "
              f"{entry['start_m'] / 1000.0:.2f} km → "
              f"{entry['end_m'] / 1000.0:.2f} km "
              f"of {entry['total_m'] / 1000.0:.2f} km")


# ============================================================
# Layout
# ============================================================

@dataclass
class CardMetrics:
    pad: int
    time_h: int
    time_gap: int
    header_h: int
    row_h: int
    name_row: int
    width: int
    height: int
    column_gap: int
    pill_w: int
    value_w: int
    dist_w: int
    gap_w: int
    gap_pull: int


@dataclass
class Layout:
    width: int
    height: int
    margin: int
    card: tuple
    map: tuple | None
    profile: tuple | None
    bar_thickness: int
    bar_edge: str
    metrics: CardMetrics
    f_label: object
    f_value: object
    f_gap: object
    f_title: object


def measure_card(fonts, stat_mode: str, with_name: bool,
                 name: str = "", with_dist: bool = False,
                 track_count: int = 2, labels=()) -> CardMetrics:
    """Return the card size. The size does not change during the video."""
    f_label, f_value, f_gap, f_title = fonts
    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    if stat_mode == "pace":
        sample = "00:00 /km"
    else:
        sample = "000.0 km/h"
    value_w = probe.textlength(sample, font=f_value)
    sub_w = probe.textlength(f"AVG {sample}  ·  HR 000", font=f_label)
    time_w = (probe.textlength("TIME", font=f_label) + 10
              + probe.textlength("0:00:00.0", font=f_gap))
    pill_labels = labels or ("ME", "COMP1")
    pill_w = max(probe.textlength(text, font=f_label)
                 for text in pill_labels) + 14
    pill_w = max(pill_w, probe.textlength("ATHLETE", font=f_label))
    dist_w = probe.textlength("000.00 km", font=f_label) if with_dist else 0
    gap_w = probe.textlength("+0000.0 s", font=f_value)

    pad = max(10, int(round(f_label.size * 0.8)))
    column_gap = max(8, int(round(f_label.size * 0.8)))
    columns = 3 + (1 if with_dist else 0)
    content_w = (pill_w + value_w + dist_w + gap_w
                 + column_gap * (columns - 1))
    if time_w > content_w:
        value_w += time_w - content_w
        content_w = time_w
    sub_content_w = (pill_w + sub_w + dist_w + gap_w
                     + column_gap * (columns - 1))
    gap_pull = int(round(gap_w * 0.25))
    width = int(round(max(content_w, sub_content_w))) - gap_pull + pad * 2
    value_h = int(round(f_value.size * 1.1))
    small_h = int(round(f_label.size * 1.45))
    row_h = value_h + small_h
    time_h = int(round(f_gap.size * 1.25))
    time_gap = max(12, int(round(f_label.size * 1.75)))
    header_h = int(round(f_label.size * 1.5))
    name_row = int(round(f_title.size * 1.6)) if with_name else 0
    height = (pad * 2 + name_row + time_h + time_gap + header_h
              + row_h * max(1, track_count))
    return CardMetrics(pad=pad, time_h=time_h, time_gap=time_gap,
                       header_h=header_h, row_h=row_h, name_row=name_row,
                       width=width, height=height, column_gap=column_gap,
                       pill_w=int(round(pill_w)), value_w=int(round(value_w)),
                       dist_w=int(round(dist_w)), gap_w=int(round(gap_w)),
                       gap_pull=gap_pull)


def build_layout(args, has_map: bool, has_profile: bool,
                 name: str = "", labels=(), track_count: int | None = None
                 ) -> Layout:
    width, height = args.width, args.height
    scale = min(width, height) / 1080.0
    margin = max(18, int(round(g.MARGIN * scale)))

    f_label = g.load_font(max(11, int(round(17 * scale))), args.font)
    f_value = g.load_font(max(16, int(round(38 * scale))), args.font)
    f_gap = g.load_font(max(18, int(round(42 * scale))), args.font)
    f_title = g.load_font(max(12, int(round(21 * scale))), args.font)
    if args.font_size:
        factor = args.font_size / 17.0
        f_label = g.load_font(int(17 * factor), args.font)
        f_value = g.load_font(int(38 * factor), args.font)
        f_gap = g.load_font(int(42 * factor), args.font)
        f_title = g.load_font(int(21 * factor), args.font)

    if track_count is None:
        track_count = len(labels) or 2
    metrics = measure_card((f_label, f_value, f_gap, f_title),
                           args.stat_mode, args.show_name, name,
                           with_dist=args.no_progress,
                           track_count=track_count, labels=labels)

    lane_h = max(16, int(round(f_label.size * 1.25)))
    bar_thickness = lane_h * track_count
    bar_edge = args.position
    col_w = int(f_label.size * 1.25) + 4
    label_space = bar_thickness + 6 + col_w * track_count
    left_in = margin + (label_space if bar_edge == "left" else 0)
    right_in = margin + (label_space if bar_edge == "right" else 0)
    top_in = margin + (bar_thickness if bar_edge == "top" else 0)
    bottom_in = margin + (bar_thickness if bar_edge == "bottom" else 0)
    gap = max(12, int(round(22 * scale)))

    def side_of(value):
        return args.overlay_side if value is None else value

    items = [("card", side_of(args.card_side), metrics.width, metrics.height)]
    if has_map:
        size = args.map_size or max(80, int(round(320 * scale)))
        size = min(size, max(80, min(width, height) // 2))
        items.append(("map", side_of(args.map_side), size, size))
    if has_profile:
        graph_w = args.graph_width or max(160, int(round(480 * scale)))
        graph_h = args.graph_height or max(60, int(round(160 * scale)))
        items.append(("graph", side_of(args.graph_side), graph_w, graph_h))

    rects = {}
    for side in ("left", "right"):
        group = [list(item) for item in items if item[1] == side]
        if not group:
            continue
        available = height - top_in - bottom_in
        total = sum(item[3] for item in group) + gap * (len(group) - 1)
        if total > available:
            for item in group:
                if item[0] != "map":
                    continue
                cut = min(item[3] - 80, total - available)
                if cut > 0:
                    item[2] -= cut
                    item[3] -= cut
                    total -= cut
        if total > available:
            for item in group:
                if item[0] != "graph":
                    continue
                cut = min(item[3] - 60, total - available)
                if cut > 0:
                    item[3] -= cut
                    total -= cut
        y = top_in + max(0, (available - total) // 2)
        for kind, _, item_w, item_h in group:
            x = left_in if side == "left" else width - right_in - item_w
            rects[kind] = (x, y, item_w, item_h)
            y += item_h + gap

    return Layout(width, height, margin, rects["card"], rects.get("map"),
                  rects.get("graph"), bar_thickness, bar_edge, metrics,
                  f_label, f_value, f_gap, f_title)


# ============================================================
# Map
# ============================================================

class RaceMap(g.MiniMap):
    """Mini-map with one position marker for each track."""

    def __init__(self, coords, size: int, bg_alpha: int, colors,
                 outline_width: int = 2):
        ratio = size / 420.0
        self.TRACK_W = max(3, int(round(3 * ratio)))
        self.DONE_W = max(4, int(round(4 * ratio)))
        super().__init__(coords, size, bg_alpha, outline_width)
        # A larger finish disc stays visible under all position dots.
        self._finish_r = max(9, round(size * 0.033))
        self._dot_r = max(8, round(size * 0.024))
        self._fracs = np.linspace(0.0, 1.0, len(self.px))
        self._colors = list(colors)
        self._layers = [Image.new("RGBA", (size, size), (0, 0, 0, 0))
                        for _ in self._colors]
        self._last = [0] * len(self._colors)

    def _xy(self, frac: float) -> tuple[float, float]:
        return (float(np.interp(frac, self._fracs, self.px)),
                float(np.interp(frac, self._fracs, self.py)))

    def _line_width(self, index: int) -> int:
        """Put the wider line of a later track under the earlier tracks."""
        if index == 0:
            return max(3, self.DONE_W - 1)
        return self.DONE_W + 3 + 2 * (index - 1)

    def _advance(self, img, start: int, end: int, color, width: int) -> int:
        if end <= start:
            return start
        draw = ImageDraw.Draw(img)
        for i in range(max(1, start + 1), end + 1):
            draw.line([(self.px[i - 1], self.py[i - 1]),
                       (self.px[i], self.py[i])],
                      fill=color, width=width)
        return end

    def render_state(self, progress) -> Image.Image:
        progress = tuple(progress)
        if len(progress) != len(self._colors):
            raise ValueError("Give one progress value for each track.")
        cursors = [int(round(min(max(frac, 0.0), 1.0) * (self.n - 1)))
                   for frac in progress]
        if any(cursor < last for cursor, last in zip(cursors, self._last)):
            # A seek backwards. Rebuild every layer.
            self._layers = [Image.new("RGBA", (self.size, self.size),
                                      (0, 0, 0, 0))
                            for _ in self._colors]
            self._last = [0] * len(self._colors)

        for index, cursor in enumerate(cursors):
            self._last[index] = self._advance(
                self._layers[index], self._last[index], cursor,
                self._colors[index], self._line_width(index))

        img = self._bg.copy()
        for layer in reversed(self._layers):
            img.alpha_composite(layer)

        draw = ImageDraw.Draw(img)
        self._dot(draw, self.px[0], self.py[0], self.COL_START,
                  r=self._start_r)
        self._finish_marker(img, self.px[-1], self.py[-1], self._finish_r)
        for index in reversed(range(len(progress))):
            x, y = self._xy(progress[index])
            self._dot(draw, x, y, self._colors[index], r=self._dot_r)
        return img


# ============================================================
# Elevation profile
# ============================================================

def profile_data(profile: SegmentProfile) -> list:
    total = profile.length_m or 1.0
    data = []
    for index, (dist, ele) in enumerate(zip(profile.distance_m,
                                            profile.elevation_m)):
        prev_ele = profile.elevation_m[index - 1] if index else ele
        prev_dist = profile.distance_m[index - 1] if index else dist
        run = max(1e-6, dist - prev_dist)
        data.append({
            "distance_km": (dist - profile.distance_m[0]) / 1000.0,
            "ele_m": ele,
            "slope_pct": (ele - prev_ele) / run * 100,
        })
    if data:
        data[-1]["distance_km"] = total / 1000.0
    return data


class RaceProfile(g.ProfileGraph):
    """Elevation profile with one playhead for each track."""

    def __init__(self, *args, colors=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.colors = list(colors)

    @staticmethod
    def _line_width(index: int) -> int:
        """Put the wider line of a later track under the earlier tracks."""
        return 5 if index == 0 else 6 + 2 * index

    def render_marks(self, progress) -> Image.Image:
        progress = tuple(progress)
        if len(progress) != len(self.colors):
            raise ValueError("Give one progress value for each track.")
        img = self._bg.copy()
        if not self._has_data or len(self._pts) < 2:
            return img
        draw = ImageDraw.Draw(img)
        xs = np.array([point[0] for point in self._pts])
        ys = np.array([point[1] for point in self._pts])

        for index in reversed(range(len(progress))):
            frac = min(max(progress[index], 0.0), 1.0)
            x = self._pad_left + self._inner_w * frac
            done = [(px, py) for px, py, _ in self._pts if px <= x]
            if x > xs[0]:
                done.append((x, float(np.interp(x, xs, ys))))
            if len(done) >= 2:
                draw.line(done, fill=self.colors[index],
                          width=self._line_width(index))

        for index in reversed(range(len(progress))):
            frac = min(max(progress[index], 0.0), 1.0)
            x = self._pad_left + self._inner_w * frac
            y = float(np.interp(x, xs, ys))
            draw.line([(x, self._pad_y),
                       (x, self._pad_y + self._inner_h)],
                      fill=self.colors[index], width=2)
            radius = 7
            draw.ellipse([x - radius - 2, y - radius - 2,
                          x + radius + 2, y + radius + 2],
                         fill=(255, 255, 255, 255))
            draw.ellipse([x - radius, y - radius,
                          x + radius, y + radius],
                         fill=self.colors[index])
        return img


# ============================================================
# Renderer
# ============================================================

class TextSprites:
    """Cache rendered text. Repeated strings become a cheap image paste."""

    def __init__(self, limit: int = 2048):
        self._items: OrderedDict = OrderedDict()
        self._limit = limit

    def get(self, text, font, fill, outline, width, anchor="la"):
        key = (text, id(font), fill, outline, width, anchor)
        item = self._items.get(key)
        if item is not None:
            self._items.move_to_end(key)
            return item
        bbox = font.getbbox(text, stroke_width=width, anchor=anchor)
        x0, y0, x1, y1 = [int(round(value)) for value in bbox]
        sprite = Image.new("RGBA", (max(1, x1 - x0), max(1, y1 - y0)),
                           (0, 0, 0, 0))
        ImageDraw.Draw(sprite).text((-x0, -y0), text, font=font, fill=fill,
                                    stroke_width=width, stroke_fill=outline,
                                    anchor=anchor)
        item = (sprite, x0, y0)
        self._items[key] = item
        if len(self._items) > self._limit:
            self._items.popitem(last=False)
        return item


@dataclass
class RenderOptions:
    background: str
    units: str
    stat_mode: str
    show_progress: bool
    outline: int
    text_color: tuple


class FrameRenderer:
    def __init__(self, race: HeadToHead, args, layout: Layout):
        self.race = race
        self.args = args
        self.layout = layout
        self.options = RenderOptions(
            background=args.background,
            units=args.units,
            stat_mode=args.stat_mode,
            show_progress=not args.no_progress,
            outline=args.outline_width,
            text_color=args.text_color,
        )
        self.me_color = race.me.color
        self.colors = [track.color for track in race.tracks]
        self._sprites = TextSprites()
        self._vsprites = {}
        self._img = None
        self.muted_color = ((80, 80, 80, 255) if args.background == "white"
                            else MUTED_COLOR)

        self.map = None
        if layout.map:
            base = max(race.tracks, key=lambda track: track.dist[-1])
            self.map = RaceMap(
                list(zip(base.lat, base.lon)),
                size=layout.map[2],
                bg_alpha=255,
                colors=self.colors,
                outline_width=max(1, args.outline_width // 2 or 1),
            )

        self.profile = None
        if layout.profile:
            data = profile_data(race.profile)
            self.profile = RaceProfile(
                data,
                metric="elevation",
                width=layout.profile[2],
                height=layout.profile[3],
                bg_alpha=255,
                outline_width=args.outline_width,
                font_small=layout.f_label,
                base_color=args.text_color,
                units=args.units,
                accent_color=self.me_color,
                show_gain=False,
                colors=self.colors,
            )

        self._canvas = {
            "transparent": (0, 0, 0, 0),
            "greenscreen": (0, 255, 0, 255),
            "green": (0, 255, 0, 255),
            "grey": (128, 128, 128, 255),
            "gray": (128, 128, 128, 255),
            "black": (0, 0, 0, 255),
            "blue": (0, 0, 255, 255),
            "white": (255, 255, 255, 255),
        }.get(args.background, (0, 0, 0, 0))

    # Text ----------------------------------------------------

    def _text(self, draw, xy, text, font, fill, anchor="la"):
        outline = (0, 0, 0, 255)
        if self._img is not None:
            sprite, x0, y0 = self._sprites.get(
                text, font, fill, outline, self.options.outline, anchor)
            self._img.alpha_composite(
                sprite, (int(xy[0]) + x0, int(xy[1]) + y0))
            return
        draw.text(xy, text, font=font, fill=fill,
                  stroke_width=self.options.outline,
                  stroke_fill=outline, anchor=anchor)

    # Frame ---------------------------------------------------

    def render_image(self, race_time: float) -> Image.Image:
        layout = self.layout
        state = self.race.state_at(race_time)
        img = Image.new("RGBA", (layout.width, layout.height),
                        self._canvas)
        self._img = img
        draw = ImageDraw.Draw(img)

        self._draw_card(img, draw, state)

        if self.map is not None and layout.map is not None:
            map_img = self.map.render_state(state.progress)
            img.alpha_composite(map_img, (layout.map[0], layout.map[1]))

        if self.profile is not None and layout.profile is not None:
            profile_img = self.profile.render_marks(state.progress)
            img.alpha_composite(profile_img,
                                (layout.profile[0], layout.profile[1]))

        if self.options.show_progress:
            self._draw_bar(img, draw, state)

        return img

    def render(self, race_time: float) -> bytes:
        """Return BGRA pixels. FFmpeg ignores alpha when the canvas is opaque."""
        return self.render_image(race_time).tobytes("raw", "BGRA")

    # Card ----------------------------------------------------

    def _draw_card(self, img, draw, state: RaceState):
        x, y = self.layout.card[:2]
        metrics = self.layout.metrics
        pad = metrics.pad
        f_label = self.layout.f_label
        f_gap = self.layout.f_gap

        columns = self._card_columns(x + pad)
        cursor = y + pad
        if self.args.show_name:
            self._text(draw, (x, cursor), self.race.profile.name,
                       self.layout.f_title, self.muted_color)
            cursor += metrics.name_row

        # TIME, aligned with the athlete and pace columns.
        self._text(draw, (columns["athlete"],
                          cursor + (metrics.time_h - f_label.size) // 2),
                   "TIME", f_label, self.muted_color)
        self._text(draw, (columns["value"],
                          cursor + (metrics.time_h - f_gap.size) // 2 - 2),
                   fmt_clock(state.t), f_gap, self.options.text_color)
        cursor += metrics.time_h + metrics.time_gap

        header_y = cursor + (metrics.header_h - f_label.size) // 2
        stat_label = ("PACE" if self.options.stat_mode == "pace"
                      else "SPEED")
        headers = [("ATHLETE", "athlete", "la"),
                   (stat_label, "value", "la")]
        if metrics.dist_w:
            headers.append(("DIST", "dist", "la"))
        headers.append(("GAP", "gap", "ra"))
        for text, key, anchor in headers:
            self._text(draw, (columns[key], header_y), text, f_label,
                       self.muted_color, anchor=anchor)
        cursor += metrics.header_h

        for track, frac, gap, color in zip(
                self.race.tracks, state.progress,
                state.gaps_to_leader, self.colors):
            self._draw_athlete(draw, columns, cursor, track, frac, gap, color)
            cursor += metrics.row_h

    def _card_columns(self, x: int) -> dict:
        """Return the left edge of each card column and the gap right edge."""
        metrics = self.layout.metrics
        columns = {"athlete": x}
        x += metrics.pill_w + metrics.column_gap
        columns["value"] = x
        x += metrics.value_w + metrics.column_gap
        if metrics.dist_w:
            columns["dist"] = x
            x += metrics.dist_w + metrics.column_gap
        columns["gap"] = x + metrics.gap_w - metrics.gap_pull
        return columns

    def _draw_athlete(self, draw, columns, y, track, frac, gap, color):
        metrics = self.layout.metrics
        f_label = self.layout.f_label
        font = self.layout.f_value
        text = self.options.text_color

        pill_text = track.label.upper()
        pill_w = int(draw.textlength(pill_text, font=f_label)) + 14
        pill_h = int(f_label.size * 1.35)
        pill_y = y + (metrics.row_h - pill_h) // 2
        self._pill(draw, columns["athlete"], pill_y, pill_w, pill_h,
                   color, pill_text, f_label)

        value = self._main_value(track, frac)
        value_h = int(round(font.size * 1.1))
        value_y = y + (value_h - font.size) // 2 - int(font.size * 0.08)
        self._text(draw, (columns["value"], value_y), value, font, text)

        hr = track.hr_at(frac)
        hr_text = (str(hr) if hr else
                   (str(int(round(track.avg_hr))) if track.avg_hr else "--"))
        small_h = int(round(f_label.size * 1.45))
        small_y = y + value_h + (small_h - f_label.size) // 2
        subtitle = (f"AVG {self._avg_value(track, frac)}"
                    f"  ·  HR {hr_text}")
        self._text(draw, (columns["value"], small_y), subtitle, f_label,
                   self.muted_color)

        if metrics.dist_w:
            dist = fmt_metres(frac * self.race.length_m, self.options.units)
            dist_y = y + (metrics.row_h - f_label.size) // 2
            self._text(draw, (columns["dist"], dist_y), dist, f_label,
                       self.muted_color)

        gap_text, gap_colour = self._gap_text(gap)
        self._text(draw, (columns["gap"], value_y), gap_text, font,
                   gap_colour, anchor="ra")

    def _gap_text(self, gap: float) -> tuple:
        """Return the text and colour for a gap to the leader."""
        gap = max(0.0, gap)
        if gap < 0.05:
            return "0.0 s", (80, 220, 110, 255)
        return f"+{gap:.1f} s", (255, 90, 90, 255)

    def _main_value(self, track: Track, frac: float) -> str:
        labels = g.unit_labels(self.options.units)
        speed = track.speed_at(frac)
        if self.options.stat_mode == "speed":
            return g.fmt_speed(speed * 3.6, self.options.units)
        pace = (1000.0 / speed / 60.0) if speed > 0.2 else None
        return f"{g.fmt_pace(pace, self.options.units)} {labels['pace']}"

    def _avg_value(self, track: Track, frac: float) -> str:
        labels = g.unit_labels(self.options.units)
        seconds = track.time_at(frac)
        metres = frac * self.race.length_m
        if seconds <= 0 or metres <= 0:
            return "--"
        if self.options.stat_mode == "speed":
            speed = (metres / seconds) * 3.6
            return g.fmt_speed(speed, self.options.units)
        pace = (seconds / 60.0) / (metres / 1000.0)
        return f"{g.fmt_pace(pace, self.options.units)} {labels['pace']}"

    def _pill(self, draw, x, y, w, h, color, text, font):
        try:
            draw.rounded_rectangle([x, y, x + w, y + h],
                                   radius=max(3, h // 3), fill=color)
        except AttributeError:
            draw.rectangle([x, y, x + w, y + h], fill=color)
        fill = ((0, 0, 0, 255) if g._luminance(color) > 140
                else (255, 255, 255, 255))
        draw.text((x + w / 2, y + h / 2), text, font=font, fill=fill,
                  anchor="mm")

    # Progress bar --------------------------------------------

    def _lane_bounds(self, start: int, stop: int, count: int) -> list:
        """Split one bar edge into one lane for each track."""
        span = stop - start
        return [start + int(round(span * index / count))
                for index in range(count + 1)]

    def _draw_bar(self, img, draw, state: RaceState):
        layout = self.layout
        thickness = layout.bar_thickness
        width = layout.width
        height = layout.height
        progress = [min(max(frac, 0.0), 1.0) for frac in state.progress]
        count = len(progress)

        if layout.bar_edge in ("top", "bottom"):
            if layout.bar_edge == "top":
                y0, y1 = 0, thickness
            else:
                y0, y1 = height - thickness, height
            bounds = self._lane_bounds(y0, y1, count)
            for index, frac in enumerate(progress):
                end = int(width * frac)
                if end > 0:
                    draw.rectangle([0, bounds[index], end, bounds[index + 1]],
                                   fill=self.colors[index])
            self._draw_bar_distance(draw, state)
            return

        if layout.bar_edge == "left":
            x0, x1 = 0, thickness
        else:
            x0, x1 = width - thickness, width
        bounds = self._lane_bounds(x0, x1, count)
        for index, frac in enumerate(progress):
            end = int(height * frac)
            if end > 0:
                draw.rectangle([bounds[index], 0, bounds[index + 1], end],
                               fill=self.colors[index])
        self._draw_bar_distance(draw, state)

    def _draw_bar_distance(self, draw, state: RaceState):
        """Put each distance at the head of its own bar lane."""
        layout = self.layout
        font = layout.f_label
        length = self.race.length_m
        progress = [min(max(frac, 0.0), 1.0) for frac in state.progress]

        if layout.bar_edge in ("top", "bottom"):
            if layout.bar_edge == "top":
                y0 = 0
            else:
                y0 = layout.height - layout.bar_thickness
            bounds = self._lane_bounds(y0, y0 + layout.bar_thickness,
                                       len(progress))
            for index, frac in enumerate(progress):
                head = int(layout.width * frac)
                text = fmt_metres(frac * length, self.options.units)
                tw = int(draw.textlength(text, font=font))
                lane_h = bounds[index + 1] - bounds[index]
                text_y = (bounds[index]
                          + (lane_h - font.size) // 2
                          - int(font.size * 0.05))
                if head > tw + 10:
                    x, anchor = head - 6, "ra"
                else:
                    x, anchor = head + 6, "la"
                self._text(draw, (x, text_y), text, font,
                           self.options.text_color, anchor=anchor)
            return

        margin = layout.margin
        row_h = int(font.size * 1.25)
        labels = [fmt_metres(frac * length, self.options.units)
                  for frac in progress]
        widths = [int(draw.textlength(text, font=font)) for text in labels]
        col_w = row_h + 4
        for index, (frac, text, tw) in enumerate(
                zip(progress, labels, widths)):
            head = int(layout.height * frac)
            y = min(max(head - tw // 2, margin),
                    layout.height - margin - tw)
            if layout.bar_edge == "left":
                x = layout.bar_thickness + 6 + index * col_w
            else:
                x = (layout.width - layout.bar_thickness - 6 - col_w
                     - index * col_w)
            self._text_vertical((x, y), text, font,
                                self.colors[index], tw, row_h)

    def _text_vertical(self, xy, text, font, fill, tw, th):
        """Draw the label turned 90 degrees, so it fits beside a side bar."""
        key = (text, id(font), fill)
        rotated = self._vsprites.get(key)
        if rotated is None:
            pad = 2
            sprite = Image.new("RGBA", (tw + pad * 2, th + pad * 2),
                               (0, 0, 0, 0))
            ImageDraw.Draw(sprite).text(
                (pad, pad), text, font=font, fill=fill,
                stroke_width=self.options.outline,
                stroke_fill=(0, 0, 0, 255))
            rotated = sprite.rotate(-90, expand=True)
            if len(self._vsprites) > 256:
                self._vsprites.clear()
            self._vsprites[key] = rotated
        self._img.alpha_composite(rotated, (int(xy[0]), int(xy[1])))


# ============================================================
# Encoding
# ============================================================

def _ffmpeg() -> str:
    import shutil
    binary = shutil.which("ffmpeg")
    if not binary:
        sys.exit("❌  FFmpeg not found. Install FFmpeg.")
    return binary


def _encode_speed_args(codec: str, speed: str) -> list:
    """Return the FFmpeg options that set the encoder speed."""
    if codec != "webm":
        return []
    deadline, cpu_used = ENCODE_SPEEDS[speed]
    threads = min(ENCODE_THREADS, os.cpu_count() or 1)
    return ["-deadline", deadline, "-cpu-used", cpu_used,
            "-threads", str(threads)]


def encode_video(renderer: FrameRenderer, out_path: Path, codec: str,
                 background: str, fps: int, total_s: float, speed: float,
                 pre_roll: float, encode_speed: str = "balanced"):
    """Render the frames, encode them, and write the video file."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    use_alpha = background == "transparent"
    if codec == "h264" and use_alpha:
        sys.exit("❌  H.264 cannot store alpha. Use --codec hevc or webm, "
                 "or choose an opaque background.")

    ffmpeg = _ffmpeg()
    for name in g._required_encoders(codec, background):
        if not g._ffmpeg_has_encoder(ffmpeg, name):
            sys.exit(f"❌  FFmpeg has no {name} encoder.")

    width = renderer.layout.width
    height = renderer.layout.height
    frames = max(1, int(round(total_s * fps)))

    # Write to a .part file and rename when FFmpeg has closed the file.
    # A reader never sees an incomplete MP4 (no "moov atom not found").
    temp_video = out_path.with_name(
        out_path.stem + ".part" + out_path.suffix)
    mov_final = None
    mov_temp = None
    if codec == "hevc" and use_alpha:
        mov_final = out_path.with_name(out_path.stem + "_transparent.mov")
        mov_temp = mov_final.with_name(
            mov_final.stem + ".part" + mov_final.suffix)
        pipe_target = str(mov_temp)
    else:
        pipe_target = str(temp_video)

    command = g._pipe_command(ffmpeg, codec, background, width, height,
                              fps, pipe_target)
    # Frames are always BGRA (four bytes per pixel).
    command = ["bgra" if part == "bgr24" else part for part in command]
    # gpx_overlay puts the target path last. Add the speed options before it.
    speed_args = _encode_speed_args(codec, encode_speed)
    if speed_args:
        command = command[:-1] + speed_args + command[-1:]
    print(f"🎬  Rendering {frames} frames ({total_s:.1f} s @ {fps} fps)")
    print(f"   Encoder   : {g.CODEC_ENCODERS[codec]}")
    if codec == "webm":
        print(f"   Speed     : {encode_speed}")
    print(f"   Background: {background}")

    import queue
    import subprocess
    import tempfile
    import threading
    err_file = tempfile.TemporaryFile()
    process = subprocess.Popen(command, stdin=subprocess.PIPE,
                               stdout=subprocess.DEVNULL, stderr=err_file,
                               start_new_session=True)
    started = time.monotonic()
    interrupted = False
    failure = None
    stopped = threading.Event()
    problems = []
    # A short queue holds the finished frames. The writer thread sends them to
    # FFmpeg while the main thread renders the next frame.
    pending = queue.Queue(maxsize=4)

    def write_frames():
        """Send the produced frames to FFmpeg in order."""
        while True:
            try:
                frame = pending.get(timeout=0.2)
            except queue.Empty:
                if stopped.is_set():
                    return
                continue
            if frame is None:
                return
            try:
                process.stdin.write(frame)
            except (BrokenPipeError, ValueError):
                problems.append(RuntimeError("FFmpeg stopped"))
                stopped.set()
                return

    writer = threading.Thread(target=write_frames, daemon=True)
    writer.start()
    try:
        for index in range(frames):
            if stopped.is_set():
                break
            video_t = index / fps
            race_t = (video_t - pre_roll) * speed
            frame = renderer.render(max(0.0, race_t))
            while True:
                try:
                    pending.put(frame, timeout=0.2)
                    break
                except queue.Full:
                    if stopped.is_set():
                        break
            if stopped.is_set():
                break
            if index % fps == 0 and index:
                elapsed = time.monotonic() - started
                rate = index / elapsed if elapsed > 0 else 0
                print(f"   {index / frames * 100:5.1f}%  "
                      f"{rate:4.1f} fps", end="\r", flush=True)
    except KeyboardInterrupt:
        interrupted = True
        print("\n⚠️  Stopped. Closing the video file…")
    except BaseException as exc:
        failure = exc
    finally:
        stopped.set()
        try:
            pending.put_nowait(None)
        except queue.Full:
            pass
        writer.join()
        try:
            process.stdin.close()
        except BrokenPipeError:
            pass
        code = process.wait()
        error = g._ffmpeg_error(err_file)
        err_file.close()

    if failure is None and problems:
        failure = problems[0]

    if failure is not None:
        temp_video.unlink(missing_ok=True)
        if mov_temp is not None:
            mov_temp.unlink(missing_ok=True)
        if isinstance(failure, RuntimeError):
            print(f"❌  FFmpeg stopped (exit {code}):\n{error}")
            sys.exit(1)
        raise failure

    if code != 0:
        temp_video.unlink(missing_ok=True)
        if mov_temp is not None:
            mov_temp.unlink(missing_ok=True)
        print(f"⚠️  FFmpeg failed:\n{error}")
        sys.exit(1)

    if codec == "hevc" and use_alpha:
        result = subprocess.run([
            ffmpeg, "-y", "-loglevel", "error", "-i", str(mov_temp),
            "-c:v", "libx265", "-crf", "18", "-preset", "fast",
            "-pix_fmt", "yuva420p10le", "-tag:v", "hvc1", str(temp_video),
        ], capture_output=True, text=True)
        if result.returncode == 0:
            temp_video.replace(out_path)
            mov_temp.replace(mov_final)
            print(f"✅  H.265 with alpha    → {out_path}")
        else:
            temp_video.unlink(missing_ok=True)
            mov_temp.replace(mov_final)
            reason = (result.stderr or "").strip().splitlines()
            if reason:
                print(f"⚠️  H.265 alpha failed: {reason[0]}")
            print(f"   The ProRes 4444 file keeps the alpha → {mov_final}")
            print("   Use --codec webm for a small alpha file.")
        return

    temp_video.replace(out_path)
    labels = {"h264": "H.264", "hevc": "H.265", "webm": "VP9 WebM"}
    if interrupted:
        print(f"\n⚠️  Stopped early. The first part is saved → {out_path}")
        sys.exit(130)
    print(f"\n✅  {labels[codec]} overlay saved → {out_path}")


def write_preview(renderer: FrameRenderer, race_time: float, path: Path):
    image = renderer.render_image(race_time)
    try:
        image.save(path)
    except OSError as exc:
        sys.exit(f"❌  Cannot write preview {path}: {exc}")
    print(f"\n✅  Preview saved → {path}")


# ============================================================
# Data loading
# ============================================================

# ============================================================
# CLI
# ============================================================

def build_parser():
    ap = argparse.ArgumentParser(
        description="Head-to-head overlay video for activity files.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    ap.add_argument("--version", action="version",
                    version=f"%(prog)s {__version__}")
    ap.add_argument("target", nargs="?", metavar="TARGET",
                    help="the first activity file (FIT, GPX, or TCX)")
    ap.add_argument("files", nargs="*", metavar="COMPARE",
                    help="one to three more activity files for a local "
                         "comparison; the first file is me")
    ap.add_argument("--dump", action="store_true",
                    help="print the parsed summary and exit")
    ap.add_argument("--match-tolerance", type=float,
                    default=MATCH_TOLERANCE_M, metavar="METRES",
                    help="largest gap between two points of a match "
                         "(default: %(default)s)")
    ap.add_argument("--min-match", type=float, default=MATCH_MIN_M,
                    metavar="METRES",
                    help="shortest common portion to accept "
                         "(default: %(default)s)")

    ap.add_argument("--output", default=None)
    ap.add_argument("--codec", default=None, choices=["h264", "hevc", "webm"])
    ap.add_argument("--encode-speed", default="balanced",
                    choices=list(ENCODE_SPEEDS),
                    help="VP9 encoder speed (default: %(default)s). "
                         "Fast makes a bigger file and a shorter render.")
    ap.add_argument("--resolution", default="fullhd",
                    choices=list(RESOLUTIONS),
                    help="output size preset (default: fullhd)")
    ap.add_argument("--aspect", default="16:9", choices=list(ASPECTS),
                    help="canvas shape (default: 16:9)")
    ap.add_argument("--width", type=int, default=None)
    ap.add_argument("--height", type=int, default=None)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--clip-length", type=float, default=None)
    ap.add_argument("--preview", type=float, default=None, metavar="TIME")
    ap.add_argument("--preview-out", default=None)
    ap.add_argument("--pre-roll", type=float, default=1.0)
    ap.add_argument("--hold", type=float, default=3.0)

    ap.add_argument("--units", default="metric",
                    choices=["metric", "imperial"])
    ap.add_argument("--stat-mode", default=None, choices=["pace", "speed"],
                    help="show pace or speed (default: from the sport)")
    ap.add_argument("--overlay-side", default="left",
                    choices=["left", "right"],
                    help="edge for all overlays (default: left)")
    ap.add_argument("--card-side", default=None,
                    choices=["left", "right"],
                    help="edge for the compare card (default: --overlay-side)")
    ap.add_argument("--map-side", default=None,
                    choices=["left", "right"],
                    help="edge for the mini-map (default: --overlay-side)")
    ap.add_argument("--graph-side", default=None,
                    choices=["left", "right"],
                    help="edge for the profile (default: --overlay-side)")
    ap.add_argument("--map-size", type=int, default=None)
    ap.add_argument("--graph-width", type=int, default=None)
    ap.add_argument("--graph-height", type=int, default=None)
    ap.add_argument("--position", default="top",
                    choices=["top", "bottom", "left", "right"],
                    help="progress bar edge (default: top)")
    ap.add_argument("--no-map", action="store_true")
    ap.add_argument("--no-graph", action="store_true")
    ap.add_argument("--no-progress", action="store_true")
    ap.add_argument("--show-name", action="store_true",
                    help="show the segment or route name in the card")

    ap.add_argument("--label-me", default=None,
                    help="pill text for you (default: ME, or the name)")
    ap.add_argument("--label-rival", "--label-comp1", dest="label_rival",
                    default=None,
                    help="pill text for competitor 1 (default: COMP1, or "
                         "the name)")
    ap.add_argument("--label-comp2", default=None,
                    help="pill text for competitor 2 (default: COMP2, or "
                         "the name)")
    ap.add_argument("--label-comp3", default=None,
                    help="pill text for competitor 3 (default: COMP3, or "
                         "the name)")
    ap.add_argument("--name-me", default=None,
                    help="your name for the summary and dump")
    ap.add_argument("--name-comp1", default=None,
                    help="name for competitor 1")
    ap.add_argument("--name-comp2", default=None,
                    help="name for competitor 2")
    ap.add_argument("--name-comp3", default=None,
                    help="name for competitor 3")

    ap.add_argument("--font", default=None)
    ap.add_argument("--font-size", type=int, default=None)
    ap.add_argument("--outline-width", type=int, default=None,
                    help="text outline thickness (default: scaled)")
    ap.add_argument("--accent-color", default=None,
                    help="your colour as R,G,B (default: 252,82,2)")
    ap.add_argument("--rival-color", default=None,
                    help="competitor 1 colour as R,G,B (default: 64,156,255)")
    ap.add_argument("--comp2-color", default=None,
                    help="competitor 2 colour as R,G,B (default: 60,200,120)")
    ap.add_argument("--comp3-color", default=None,
                    help="competitor 3 colour as R,G,B (default: 190,120,255)")
    ap.add_argument("--text-color", default=None,
                    help="text colour as R,G,B (default: 255,255,255)")
    ap.add_argument("--background", "--bg", default="transparent",
                    choices=["transparent", "greenscreen", "green", "grey",
                             "gray", "black", "white", "blue"])
    return ap


def resolve_size(args):
    long_w, long_h = RESOLUTIONS[args.resolution]
    aspect_w, aspect_h = ASPECTS[args.aspect]
    if args.width and args.height:
        return
    if args.width:
        args.height = max(1, round(args.width * aspect_h / aspect_w))
        return
    if args.height:
        args.width = max(1, round(args.height * aspect_w / aspect_h))
        return
    if aspect_w > aspect_h:
        args.width, args.height = long_w, long_h
    elif aspect_w < aspect_h:
        args.width, args.height = long_h, long_w
    else:
        args.width = args.height = long_h


def resolve_output(args, codec: str, default_base: str) -> Path:
    """Return the output path and keep the suffix in step with the codec."""
    expected = ".webm" if codec == "webm" else ".mp4"
    output = Path(args.output or f"{default_base}{expected}")
    suffix = output.suffix.lower()
    if not suffix:
        return output.with_suffix(expected)
    if suffix != expected:
        sys.exit(f"❌  --codec {codec} writes a {expected} file. "
                 f"Change --output or the codec.")
    return output


def print_summary(race: HeadToHead):
    profile = race.profile
    kind = "Route" if profile.segment_id is None else "Segment"
    ele_note = (f"  {profile.grade_pct:.1f}%  +{profile.net_gain_m:.0f} m"
                if profile.elevation_m else "")
    print(f"\n   {kind:<9} : {profile.name}")
    if race.sport:
        print(f"   {'Sport':<9} : {race.sport}")
    print(f"   Length    : {profile.length_m:.0f} m{ele_note}")
    state = race.state_at(race.duration)
    for track, gap in zip(race.tracks, state.gaps_to_leader):
        gap_text = "0.0 s" if gap < 0.05 else f"+{gap:.1f} s"
        print(f"   {track.label:<9} : {track.name}  "
              f"{fmt_short_time(track.elapsed)}  "
              f"{len(track.t)} points  {gap_text}")
    print()


def choose_stat_mode(race: HeadToHead, current: str | None) -> str:
    """Return speed for cycling, pace for running, and a fallback."""
    if current:
        return current
    if race.sport == "cycling":
        return "speed"
    if race.sport == "running":
        return "pace"
    # An unknown sport falls back to the average speed.
    avg = race.length_m / max(1.0, race.me.elapsed) * 3.6
    return "speed" if avg > 20 else "pace"


def _round_overlap(overlap: dict) -> dict:
    """Round the numbers in the overlap report for JSON output."""
    result = {}
    for key, value in overlap.items():
        if key == "tracks":
            result[key] = [
                {name: (round(item, 1) if isinstance(item, float) else item)
                 for name, item in entry.items()}
                for entry in value
            ]
        elif isinstance(value, float):
            result[key] = round(value, 1)
        else:
            result[key] = value
    return result


def _track_payload(track: Track) -> dict:
    return {"label": track.label, "name": track.name,
            "effort_id": track.effort_id, "elapsed_s": track.elapsed}


def dump_payload(race: HeadToHead, mode: str, overlap: dict | None = None):
    payload = {
        "mode": mode,
        "segment": race.profile.name,
        "length_m": race.length_m,
        "me": _track_payload(race.me),
        "competitors": [_track_payload(track)
                        for track in race.competitors],
        # The first competitor keeps the old key for older readers.
        "rival": _track_payload(race.rival),
    }
    if race.sport:
        payload["sport"] = race.sport
    if overlap is not None:
        payload["overlap"] = _round_overlap(overlap)
    return payload


def validate_args(args):
    """Stop with a message when a numeric option is out of range."""
    if args.speed <= 0:
        sys.exit("❌  --speed must be greater than 0.")
    if args.pre_roll < 0 or args.hold < 0:
        sys.exit("❌  --pre-roll and --hold must be 0 or more.")
    if args.fps <= 0:
        sys.exit("❌  --fps must be greater than 0.")
    if args.clip_length is not None and args.clip_length <= 0:
        sys.exit("❌  --clip-length must be greater than 0.")
    if args.match_tolerance <= 0:
        sys.exit("❌  --match-tolerance must be greater than 0.")
    if args.min_match <= 0:
        sys.exit("❌  --min-match must be greater than 0.")
    if args.width is not None and args.width <= 0:
        sys.exit("❌  --width must be greater than 0.")
    if args.height is not None and args.height <= 0:
        sys.exit("❌  --height must be greater than 0.")
    if args.font_size is not None and args.font_size <= 0:
        sys.exit("❌  --font-size must be greater than 0.")
    for name in ("map_size", "graph_width", "graph_height"):
        value = getattr(args, name)
        if value is not None and value <= 0:
            sys.exit(f"❌  --{name.replace('_', '-')} must be greater "
                     "than 0.")
    if args.outline_width is not None and args.outline_width < 0:
        sys.exit("❌  --outline-width must be 0 or more.")


def configure_style(args):
    """Set the colours from the options and the background."""
    args.accent_color = (parse_colour(args.accent_color)
                         if args.accent_color else ME_COLOR)
    args.rival_color = (parse_colour(args.rival_color)
                        if args.rival_color else RIVAL_COLOR)
    args.comp2_color = (parse_colour(args.comp2_color)
                        if args.comp2_color else COMP2_COLOR)
    args.comp3_color = (parse_colour(args.comp3_color)
                        if args.comp3_color else COMP3_COLOR)
    if args.text_color:
        args.text_color = parse_colour(args.text_color)
    elif args.background == "white":
        # White text on a white background is unreadable.
        args.text_color = (0, 0, 0, 255)
    else:
        args.text_color = g.DEFAULT_TEXT


def print_race(race: HeadToHead, overlap: dict | None = None):
    """Print the race summary and the overlap report."""
    print_summary(race)
    if overlap is not None:
        print_overlap(overlap)


def print_dump(race: HeadToHead, mode: str, overlap: dict | None = None):
    """Print the JSON result for --dump."""
    print(json.dumps(dump_payload(race, mode, overlap), indent=2))


def file_output_bases(race: HeadToHead) -> tuple:
    """Return the default video name and preview name for a file race."""
    base = (f"h2h_{slugify(race.me.name)[:40]}_vs_"
            f"{slugify(race.rival.name)[:40]}")
    if len(race.competitors) > 1:
        base += f"_and_{len(race.competitors) - 1}_more"
    return base, f"{base}_preview"


def render_race(race: HeadToHead, args, output_base: str,
                preview_base: str) -> str:
    """Render one preview frame or one video. Return the output kind."""
    args.stat_mode = choose_stat_mode(race, args.stat_mode)

    resolve_size(args)
    if args.outline_width is None:
        args.outline_width = max(
            1, int(round(2 * min(args.width, args.height) / 1080)))
    has_graph = not args.no_graph and bool(race.profile.elevation_m)
    layout = build_layout(args, not args.no_map, has_graph,
                          race.profile.name if args.show_name else "",
                          labels=[track.label for track in race.tracks],
                          track_count=len(race.tracks))
    renderer = FrameRenderer(race, args, layout)

    if args.preview is not None:
        out = Path(args.preview_out or f"{preview_base}.png")
        write_preview(renderer, args.preview, out)
        return "preview"

    duration = max(args.pre_roll + race.duration / max(args.speed, 1e-9),
                   0.1) + args.hold
    if args.clip_length:
        duration = min(duration, args.clip_length)

    codec = args.codec
    if codec is None:
        # libx265 needs a special build for alpha, so VP9 is the safe
        # default for a transparent overlay.
        codec = "webm" if args.background == "transparent" else "h264"
        if codec == "webm":
            print("ℹ️  A transparent overlay uses VP9 WebM. For an MP4 "
                  "use:\n"
                  "   --background black --codec h264\n")

    output = resolve_output(args, codec, output_base)
    encode_video(renderer, output, codec, args.background, args.fps,
                 duration, args.speed, args.pre_roll, args.encode_speed)
    return "video"


def main(argv=None) -> int:
    args = build_parser().parse_intermixed_args(argv)

    if not args.target:
        sys.exit("❌  Give two to four activity files (FIT, GPX, or TCX).")

    validate_args(args)

    file_paths = [args.target, *args.files]
    if not args.files:
        sys.exit("❌  Give a second activity file to compare.")
    if not is_activity_file(args.target):
        sys.exit("❌  Give two to four FIT, GPX, or TCX files.")
    if len(file_paths) > MAX_ACTIVITY_FILES:
        sys.exit(f"❌  Give two to {MAX_ACTIVITY_FILES} activity files.")
    for value in file_paths:
        path = Path(value).expanduser()
        if not path.is_file():
            sys.exit(f"❌  File not found: {value}")

    configure_style(args)

    overlap = None
    try:
        race, overlap = build_file_race(args.target, args.files, args)
    except ValueError as exc:
        sys.exit(f"❌  Cannot compare the files: {exc}")

    print_race(race, overlap)
    if args.dump:
        print_dump(race, "files", overlap)
        return 0

    output_base, preview_base = file_output_bases(race)
    render_race(race, args, output_base, preview_base)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit("\n⚠️  Stopped.")
