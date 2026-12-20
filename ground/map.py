"""Braille world map: terrain relief, day/night shading and a one-orbit ground track.

Each character cell holds 2x4 dots but only one colour, so the two carry different things:
dot density draws the terrain, and cell colour draws the daylight.
"""

import gzip
import json
import math
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from typing import NamedTuple

from rich.text import Text

from world.frames import eci_to_ecef, eci_to_geodetic, gmst_rad
from world.orbit import State, gravity_accel, rk4_step
from world.sun import is_in_eclipse, sun_direction_eci

type Ring = list[list[float]]
type Dot = tuple[int, int]
type Cell = tuple[int, int]

# Natural Earth 1:50m land and lake outlines (public domain), as [lon, lat] rings
_COASTLINES = Path(__file__).parent / "data" / "coastlines.json.gz"

# Mean elevation on a 0.5 degree grid from 85N 180W, one byte per cell in units of 25 m, averaged
# from the Terrain Tiles open dataset (SRTM, GMTED2010, ETOPO1; registry.opendata.aws/terrain-tiles)
_ELEVATION = Path(__file__).parent / "data" / "elevation.bin.gz"
_GRID_COLS, _GRID_ROWS, _GRID_STEP, _GRID_UNIT_M = 720, 340, 0.5, 25.0

# The track never passes 83 degrees, so cropping the polar strips buys a larger map
LAT_MAX = 85.0

# Unicode braille (U+2800..U+28FF) maps 8 bits to a 2x4 dot grid per character cell
_DOT_BITS = (
    (0x01, 0x08),
    (0x02, 0x10),
    (0x04, 0x20),
    (0x40, 0x80),
)

# Twilight indigo-slate land (night -> day) + warm champagne-gold orbit track
# Each pair runs from lowland to high ground
_FILL_NIGHT, _FILL_DAY = ("#3b4463", "#65739c"), ("#7485b3", "#c9d5f5")
_COAST_NIGHT, _COAST_DAY = ("#566389", "#6f7da8"), ("#a3b4df", "#dbe4fb")
_TRACK_PAST = ("#f9c67c", "#80674a")  # now, half an orbit ago
_TRACK_NEXT = ("#b59a78", "#6f6559")  # now, half an orbit ahead
_TRACK_SHADOW = "#6c6a92"  # tint for the stretch in Earth's shadow
_SAT_MARKER = "bold #fff7ed"
_SHADES = 16

_TRACK_STEP_S = 20

# Bayer matrix: the order in which the dots of a 4x4 tile switch on as density rises, arranged so
# that any number of lit dots is spread as evenly as possible
_BAYER = ((0, 8, 2, 10), (12, 4, 14, 6), (3, 11, 1, 9), (15, 7, 13, 5))


class LandLayer(NamedTuple):
    """Rasterised land: the lit dots, which of them are coast, and each cell's height (0..1)."""

    dots: frozenset[Dot]
    coast: frozenset[Dot]
    height: dict[Cell, float]


def _blend(a: str, b: str, t: float) -> str:
    """Mix two '#rrggbb' colours; t = 0 gives a, t = 1 gives b."""
    pairs = ((int(a[i : i + 2], 16), int(b[i : i + 2], 16)) for i in (1, 3, 5))
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in pairs)


@lru_cache(maxsize=1024)
def _ramp(pair: tuple[str, str], step: int) -> str:
    """Colour at step 0.._SHADES-1 between a pair."""
    return _blend(pair[0], pair[1], step / (_SHADES - 1))


@lru_cache(maxsize=1024)
def _land_colour(is_coast: bool, daylight: int, height: int) -> str:
    """Land colour for quantised daylight and height, with coasts picked out brighter."""
    night, day = (_COAST_NIGHT, _COAST_DAY) if is_coast else (_FILL_NIGHT, _FILL_DAY)
    return _blend(_ramp(night, height), _ramp(day, height), daylight / (_SHADES - 1))


@lru_cache(maxsize=1024)
def _track_colour(is_past: bool, in_eclipse: bool, age: int) -> str:
    colour = _ramp(_TRACK_PAST if is_past else _TRACK_NEXT, age)
    return _blend(colour, _TRACK_SHADOW, 0.65) if in_eclipse else colour


def map_size(max_cols: int, max_rows: int) -> tuple[int, int]:
    """Largest (cols, rows) that fits while keeping a degree square in both directions."""
    cols_per_row = 4 * (180.0 / LAT_MAX) / 2
    cols = min(max_cols, int(max_rows * cols_per_row))
    return cols, max(1, round(cols / cols_per_row))


class Projection(NamedTuple):
    """Equirectangular projection onto a dot grid: longitude and latitude are both linear."""

    width: int
    height: int

    def to_dot(self, lon_deg: float, lat_deg: float) -> tuple[float, float]:
        """Continuous dot coordinates, where dot n spans [n, n + 1)."""
        return (
            (lon_deg + 180.0) / 360.0 * self.width,
            (LAT_MAX - lat_deg) / (2.0 * LAT_MAX) * self.height,
        )

    def lat(self, py: float) -> float:
        return LAT_MAX - py / self.height * 2.0 * LAT_MAX


def _fill_rings(rings: Iterable[Ring], proj: Projection) -> set[Dot]:
    """Every dot whose centre is inside the rings, by even-odd scanline fill.

    Walking along a row of dots, each outline crossed switches between outside and inside. Holes
    need no special case, since they are simply two more crossings.
    """
    crossings: list[list[float]] = [[] for _ in range(proj.height)]
    for ring in rings:
        dots = [proj.to_dot(lon, lat) for lon, lat in ring]
        for (x0, y0), (x1, y1) in pairwise(dots):
            first = max(0, math.ceil(min(y0, y1) - 0.5))
            last = min(proj.height, math.ceil(max(y0, y1) - 0.5))
            for py in range(first, last):
                crossings[py].append(x0 + (py + 0.5 - y0) * (x1 - x0) / (y1 - y0))

    inside: set[Dot] = set()
    for py, xs in enumerate(crossings):
        xs.sort()
        for left, right in zip(xs[::2], xs[1::2], strict=False):
            first = max(0, math.ceil(left - 0.5))
            last = min(proj.width, math.ceil(right - 0.5))
            inside.update((px, py) for px in range(first, last))
    return inside


def _dot_elevations(proj: Projection) -> list[list[float]]:
    """Mean elevation (m) beneath each dot."""
    grid = gzip.decompress(_ELEVATION.read_bytes())

    def spans(count: int, cells: int) -> list[range]:
        edges = [round(i * cells / count) for i in range(count + 1)]
        return [range(min(a, cells - 1), max(a + 1, b)) for a, b in pairwise(edges)]

    cols = spans(proj.width, _GRID_COLS)
    out = []
    for rows in spans(proj.height, _GRID_ROWS):
        lines = [grid[r * _GRID_COLS : (r + 1) * _GRID_COLS] for r in rows]
        out.append(
            [
                sum(sum(line[c.start : c.stop]) for line in lines)
                * _GRID_UNIT_M
                / (len(lines) * len(c))
                for c in cols
            ]
        )
    return out


def _relief(elev: list[list[float]], px: int, py: int, dot_km: float) -> float:
    """Dot density 0..1: rises with height, and with slopes that face a light in the north-west."""
    row = elev[py]
    west, east = row[px - 1], row[(px + 1) % len(row)]
    north = elev[max(0, py - 1)][px]
    south = elev[min(len(elev) - 1, py + 1)][px]
    slope = ((east - west) + (south - north)) / (2.0 * dot_km)  # m per km
    height = min(1.0, row[px] / 5_000.0)
    return max(0.25, min(0.95, 0.22 + 0.85 * height**0.85 + 0.03 * slope))


@lru_cache(maxsize=8)
def _land_layer(cols: int, rows: int) -> LandLayer:
    """Rasterise coastline and relief once per map size."""
    proj = Projection(cols * 2, rows * 4)
    outlines = json.loads(gzip.decompress(_COASTLINES.read_bytes()))
    land = _fill_rings(outlines["land"], proj) - _fill_rings(outlines["lakes"], proj)
    elev = _dot_elevations(proj)
    dot_km = 40_075.0 / proj.width

    dots: set[Dot] = set()
    coast: set[Dot] = set()
    for px, py in land:
        around = ((px - 1, py), (px + 1, py), (px, py - 1), (px, py + 1))
        if any(
            (x, y) not in land and 0 <= x < proj.width and 0 <= y < proj.height for x, y in around
        ):
            coast.add((px, py))
        elif _relief(elev, px, py, dot_km) > (_BAYER[py % 4][px % 4] + 0.5) / 16:
            dots.add((px, py))

    height: dict[Cell, float] = {}
    for r in range(rows):
        for c in range(cols):
            tiles = [elev[r * 4 + dy][c * 2 + dx] for dy in range(4) for dx in range(2)]
            height[(r, c)] = min(1.0, max(tiles) / 5_000.0) ** 0.75
    return LandLayer(frozenset(dots | coast), frozenset(coast), height)


class TrackPoint(NamedTuple):
    """One propagated sample; age is in orbits, negative for the past."""

    age: float
    lon_deg: float
    lat_deg: float
    in_eclipse: bool


def sample_ground_track(state: State, utc: datetime, period_s: float) -> list[TrackPoint]:
    """Propagate half an orbit back and half ahead, in time order.

    Samples sit on whole multiples of _TRACK_STEP_S in UTC rather than at offsets from now, so the
    drawn line stays put between frames instead of shimmering as Kestrel moves.
    """
    grid_utc = datetime.fromtimestamp(utc.timestamp() // _TRACK_STEP_S * _TRACK_STEP_S, tz=UTC)
    grid_state = rk4_step(state, (grid_utc - utc).total_seconds(), accel_fn=gravity_accel)

    def point(at: State, when: datetime) -> TrackPoint:
        lat, lon, _ = eci_to_geodetic(at, when)
        age = (when - utc).total_seconds() / period_s
        return TrackPoint(age, lon, lat, is_in_eclipse(at, sun_direction_eci(when)))

    def walk(direction: int) -> Iterator[TrackPoint]:
        cur = grid_state
        for i in range(1, int(0.5 * period_s // _TRACK_STEP_S) + 1):
            cur = rk4_step(cur, float(direction * _TRACK_STEP_S), accel_fn=gravity_accel)
            yield point(cur, grid_utc + timedelta(seconds=direction * i * _TRACK_STEP_S))

    past = [*reversed(list(walk(-1))), point(grid_state, grid_utc)]
    return [*past, point(state, utc), *walk(1)]


class TrackDot(NamedTuple):
    """One dot of a drawn track; is_gap marks every other dot, for drawing a dotted line."""

    dot: Dot
    point: TrackPoint
    is_gap: bool


def _trace(points: list[TrackPoint], proj: Projection) -> list[TrackDot]:
    """Dots along a track as a clean one-dot-wide line."""
    path: list[TrackDot] = []
    for a, b in pairwise(points):
        x0, y0 = proj.to_dot(a.lon_deg, a.lat_deg)
        x1, y1 = proj.to_dot(b.lon_deg, b.lat_deg)
        # Take the short way round when a segment crosses the antimeridian
        if abs(x1 - x0) > proj.width / 2:
            x1 += math.copysign(proj.width, x0 - x1)
        steps = max(1, math.ceil(2.0 * max(abs(x1 - x0), abs(y1 - y0))))
        for i in range(steps):
            t = i / steps
            dot = (math.floor(x0 + (x1 - x0) * t) % proj.width, math.floor(y0 + (y1 - y0) * t))
            if path and path[-1].dot == dot:
                continue
            # Drop the corner of any L-shaped step, which would thicken the line
            if len(path) >= 2:
                (px, py), (qx, qy) = path[-2].dot, path[-1].dot
                if abs(dot[0] - px) == 1 and abs(dot[1] - py) == 1 and (qx == px or qy == py):
                    path.pop()
            # Alternate along whichever axis the line mostly follows, so that dots stay put
            is_gap = dot[abs(y1 - y0) > abs(x1 - x0)] % 2 == 1
            path.append(TrackDot(dot, b, is_gap))
    return path


def _daylight(cols: int, rows: int, proj: Projection, utc: datetime) -> list[list[int]]:
    """Daylight step of each cell, fading across the twilight band around the terminator."""
    sx, sy, sz = eci_to_ecef(*sun_direction_eci(utc), gmst_rad(utc))
    lons = [math.radians((c + 0.5) / cols * 360.0 - 180.0) for c in range(cols)]
    toward_sun = [math.cos(lon) * sx + math.sin(lon) * sy for lon in lons]
    out = []
    for r in range(rows):
        lat = math.radians(proj.lat(r * 4 + 2))
        cos_lat, sin_lat = math.cos(lat), math.sin(lat)
        # cos_lat * t + sin_lat * sz is the sine of the Sun's elevation
        out.append(
            [
                round(max(0.0, min(1.0, (cos_lat * t + sin_lat * sz + 0.2) / 0.4)) * (_SHADES - 1))
                for t in toward_sun
            ]
        )
    return out


def render_ground_track(
    state: State,
    utc: datetime,
    lat_deg: float,
    lon_deg: float,
    period_s: float,
    cols: int = 88,
    rows: int = 21,
) -> Text:
    """Render the map with half an orbit fading out behind Kestrel and half an orbit ahead."""
    proj = Projection(cols * 2, rows * 4)
    land = _land_layer(cols, rows)

    sat_x, sat_y = (math.floor(v) for v in proj.to_dot(lon_deg, lat_deg))

    marker = [((sat_x + dx) % proj.width, sat_y + dy) for dx in (0, 1) for dy in (0, 1)]
    # A cell has one colour, so any track dot sharing the marker's cells would turn white with it
    marker_cells = {(py // 4, px // 2) for px, py in marker}

    # Track dots, least important first so that the newest part of the line wins a shared cell
    track = sample_ground_track(state, utc, period_s)
    ahead = _trace([p for p in track if p.age >= 0.0], proj)
    behind = _trace([p for p in track if p.age <= 0.0], proj)
    drawn: list[tuple[Dot, str]] = []
    for path, is_past in ((reversed(ahead), False), (behind, True)):
        for dot, p, is_gap in path:
            # Solid where Kestrel has been, dotted where it is going
            if (dot[1] // 4, dot[0] // 2) in marker_cells or (not is_past and is_gap):
                continue
            age = round(min(1.0, 2.0 * abs(p.age)) * (_SHADES - 1))
            drawn.append((dot, _track_colour(is_past, p.in_eclipse, age)))

    # Clear a one-dot margin of land around the line so that it reads cleanly over terrain
    margin = {
        (x + dx, y + dy)
        for x, y in [*(dot for dot, _ in drawn), *marker]
        for dx in (-1, 0, 1)
        for dy in (-1, 0, 1)
    }

    land_bits: dict[Cell, int] = {}
    coast_cells: set[Cell] = set()
    for dot in land.dots - margin:
        px, py = dot
        cell = (py // 4, px // 2)
        land_bits[cell] = land_bits.get(cell, 0) | _DOT_BITS[py % 4][px % 2]
        if dot in land.coast:
            coast_cells.add(cell)

    track_cells: dict[Cell, tuple[int, str]] = {}
    for (px, py), style in [*drawn, *((dot, _SAT_MARKER) for dot in marker)]:
        if 0 <= py < proj.height:
            cell = (py // 4, px // 2)
            bits = track_cells.get(cell, (0, ""))[0]
            track_cells[cell] = (bits | _DOT_BITS[py % 4][px % 2], style)

    daylight = _daylight(cols, rows, proj, utc)
    out = Text(no_wrap=True)
    for r in range(rows):
        run, run_style = "", ""
        for c in range(cols):
            cell = (r, c)
            if cell in track_cells:
                bits, style = track_cells[cell]
            elif bits := land_bits.get(cell, 0):
                height = round(land.height[cell] * (_SHADES - 1))
                style = _land_colour(cell in coast_cells, daylight[r][c], height)
            else:
                run += " "
                continue
            if style != run_style:
                out.append(run, style=run_style)
                run, run_style = "", style
            run += chr(0x2800 + bits)
        out.append(run, style=run_style)
        if r < rows - 1:
            out.append("\n")
    return out
