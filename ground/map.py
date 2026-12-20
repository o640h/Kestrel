"""Braille world map with Natural Earth land, twilight shading, and one-orbit ground track."""

import json
import math
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

from rich.text import Text

from world.frames import eci_to_ecef, eci_to_geodetic, gmst_rad
from world.orbit import State, rk4_step
from world.sun import sun_direction_eci

_LAND_GEOJSON = Path(__file__).parent / "data" / "ne_110m_land.geojson"

# Unicode braille (U+2800..U+28FF) maps 8 bits to a 2x4 dot grid per character cell:
#   (0,0)=0x01  (1,0)=0x08
#   (0,1)=0x02  (1,1)=0x10
#   (0,2)=0x04  (1,2)=0x20
#   (0,3)=0x40  (1,3)=0x80
_DOT_BITS = (
    (0x01, 0x08),
    (0x02, 0x10),
    (0x04, 0x20),
    (0x40, 0x80),
)

# Twilight indigo-slate land (night -> day) + warm champagne-gold orbit track
_COAST_SHADES = ("#475275", "#5a6891", "#6f80ad", "#889ac7", "#a5b6e0")
_FILL_SHADES = ("#343c57", "#434e70", "#54628a", "#6778a3", "#7e90bd")
_TRACK_PAST = "#f6c177"
_TRACK_NEXT = "#7d6c5d"
_SAT_MARKER = "bold #fff7ed"


@lru_cache(maxsize=1)
def load_land_rings() -> tuple[tuple[tuple[float, float], ...], ...]:
    """Load Natural Earth 1:110m land polygon outer rings as (lon, lat) tuples."""
    with _LAND_GEOJSON.open("r", encoding="utf-8") as f:
        data = json.load(f)

    rings: list[tuple[tuple[float, float], ...]] = []
    for feature in data["features"]:
        geom = feature["geometry"]
        gtype = geom["type"]
        if gtype == "Polygon":
            polygons = [geom["coordinates"]]
        elif gtype == "MultiPolygon":
            polygons = geom["coordinates"]
        else:
            continue

        for poly in polygons:
            for ring in poly:
                rings.append(tuple((float(pt[0]), float(pt[1])) for pt in ring))

    return tuple(rings)


def sample_ground_track(
    state: State,
    utc: datetime,
    duration_s: float,
    step_s: int = 10,
) -> list[tuple[float, float]]:
    """Propagate forward (or backward if duration_s < 0) and return (lon, lat) points."""
    lat0, lon0, _ = eci_to_geodetic(state, utc)
    points: list[tuple[float, float]] = [(lon0, lat0)]

    direction = 1 if duration_s >= 0 else -1
    total_steps = int(abs(duration_s) // step_s)

    cur_state = state
    cur_utc = utc
    dt = float(direction * step_s)

    for _ in range(total_steps):
        cur_state = rk4_step(cur_state, dt)
        cur_utc += timedelta(seconds=direction * step_s)
        lat, lon, _ = eci_to_geodetic(cur_state, cur_utc)
        points.append((lon, lat))

    return points


class BrailleCanvas:
    """2x4 sub-character dot canvas rendered to Unicode braille."""

    def __init__(self, cols: int, rows: int) -> None:
        self.cols = cols
        self.rows = rows
        self.width = cols * 2
        self.height = rows * 4
        self.cells = [[0] * cols for _ in range(rows)]

    def set_pixel(self, px: int, py: int) -> None:
        if 0 <= px < self.width and 0 <= py < self.height:
            self.cells[py // 4][px // 2] |= _DOT_BITS[py % 4][px % 2]

    def draw_line(self, x0: int, y0: int, x1: int, y1: int) -> None:
        """Bresenham integer line between two sub-character pixels."""
        dx = abs(x1 - x0)
        dy = abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx - dy

        while True:
            self.set_pixel(x0, y0)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                x0 += sx
            if e2 < dx:
                err += dx
                y0 += sy

    def lon_lat_to_pixel(self, lon_deg: float, lat_deg: float) -> tuple[int, int]:
        """Equirectangular projection: full lon [-180, 180], lat [90, -90] -> (px, py)."""
        px = int((lon_deg + 180.0) / 360.0 * (self.width - 1))
        py = int((90.0 - lat_deg) / 180.0 * (self.height - 1))
        return (px, py)

    def draw_polyline(
        self,
        points: list[tuple[float, float]] | tuple[tuple[float, float], ...],
        skip_south_pole: bool = False,
    ) -> None:
        """Draw connected (lon, lat) segments, skipping antimeridian wrap jumps."""
        if len(points) < 2:
            return
        prev_lon, prev_lat = points[0]
        prev_px, prev_py = self.lon_lat_to_pixel(prev_lon, prev_lat)
        for lon, lat in points[1:]:
            px, py = self.lon_lat_to_pixel(lon, lat)
            near_pole_seam = skip_south_pole and prev_lat < -84.0 and lat < -84.0
            if abs(lon - prev_lon) <= 180.0 and not near_pole_seam:
                self.draw_line(prev_px, prev_py, px, py)
            prev_lon, prev_lat = lon, lat
            prev_px, prev_py = px, py

    def fill_polygon_stippled(self, ring: tuple[tuple[float, float], ...]) -> None:
        """Scanline-fill a (lon, lat) polygon with a subtle checkerboard stipple."""
        if len(ring) < 3:
            return
        pts = [self.lon_lat_to_pixel(lon, lat) for lon, lat in ring]
        ys = [p[1] for p in pts]
        min_y = max(0, min(ys))
        max_y = min(self.height - 1, max(ys))

        n = len(pts)
        for py in range(min_y, max_y + 1):
            xs: list[float] = []
            for i in range(n - 1):
                x0, y0 = pts[i]
                x1, y1 = pts[i + 1]
                if (y0 <= py < y1) or (y1 <= py < y0):
                    x_int = x0 + (py - y0) * (x1 - x0) / (y1 - y0)
                    xs.append(x_int)
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                x_start = max(0, math.ceil(xs[i]))
                x_end = min(self.width - 1, math.floor(xs[i + 1]))
                for px in range(x_start, x_end + 1):
                    if (px + py) % 2 == 0:
                        self.set_pixel(px, py)


@lru_cache(maxsize=8)
def _cached_land_layers(
    cols: int, rows: int
) -> tuple[tuple[tuple[int, ...], ...], tuple[tuple[int, ...], ...]]:
    """Rasterise coastlines and stippled land fill once per terminal map size."""
    coast = BrailleCanvas(cols, rows)
    fill = BrailleCanvas(cols, rows)
    for ring in load_land_rings():
        coast.draw_polyline(ring, skip_south_pole=True)
        fill.fill_polygon_stippled(ring)
    return (
        tuple(tuple(row) for row in coast.cells),
        tuple(tuple(row) for row in fill.cells),
    )


def _shade_index(
    col: int, row: int, cols: int, rows: int, sun_ecef: tuple[float, float, float]
) -> int:
    """Map solar elevation at cell centre to a 0..4 twilight shade index."""
    lon = math.radians((col + 0.5) / cols * 360.0 - 180.0)
    lat = math.radians(90.0 - (row + 0.5) / rows * 180.0)
    cos_lat = math.cos(lat)
    dot = (
        cos_lat * math.cos(lon) * sun_ecef[0]
        + cos_lat * math.sin(lon) * sun_ecef[1]
        + math.sin(lat) * sun_ecef[2]
    )
    t = max(0.0, min(1.0, (dot + 0.20) / 0.40))
    return round(t * 4)


def render_ground_track(
    state: State,
    utc: datetime,
    lat_deg: float,
    lon_deg: float,
    period_s: float,
    cols: int = 88,
    rows: int = 22,
) -> Text:
    """Render full-globe Braille map with one-orbit trail (half behind, half ahead)."""
    coast_cells, fill_cells = _cached_land_layers(cols, rows)

    half_orbit = 0.5 * period_s
    past_canvas = BrailleCanvas(cols, rows)
    past_canvas.draw_polyline(sample_ground_track(state, utc, -half_orbit, step_s=10))

    next_canvas = BrailleCanvas(cols, rows)
    next_canvas.draw_polyline(sample_ground_track(state, utc, half_orbit, step_s=10))

    # Sub-pixel 2x2 braille cluster for Kestrel so it never snaps by whole character rows
    sat_canvas = BrailleCanvas(cols, rows)
    sat_px, sat_py = sat_canvas.lon_lat_to_pixel(lon_deg, lat_deg)
    for dx in (0, 1):
        for dy in (0, 1):
            sat_canvas.set_pixel(sat_px + dx, sat_py + dy)

    sx, sy, sz = sun_direction_eci(utc)
    sun_ecef = eci_to_ecef(sx, sy, sz, gmst_rad(utc))

    out = Text()
    for r in range(rows):
        for c in range(cols):
            sat_bits = sat_canvas.cells[r][c]
            next_bits = next_canvas.cells[r][c]
            past_bits = past_canvas.cells[r][c]
            coast_bits = coast_cells[r][c]
            fill_bits = fill_cells[r][c]

            if sat_bits:
                out.append(chr(0x2800 + sat_bits), style=_SAT_MARKER)
            elif past_bits:
                out.append(chr(0x2800 + past_bits), style=_TRACK_PAST)
            elif next_bits:
                out.append(chr(0x2800 + next_bits), style=_TRACK_NEXT)
            elif coast_bits:
                idx = _shade_index(c, r, cols, rows, sun_ecef)
                out.append(chr(0x2800 + (coast_bits | fill_bits)), style=_COAST_SHADES[idx])
            elif fill_bits:
                idx = _shade_index(c, r, cols, rows, sun_ecef)
                out.append(chr(0x2800 + fill_bits), style=_FILL_SHADES[idx])
            else:
                out.append(" ")

        if r < rows - 1:
            out.append("\n")

    return out
