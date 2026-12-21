"""Sun direction (ECI) & cylindrical Earth shadow model."""

import math
from datetime import datetime

from world.constants import R_EARTH
from world.frames import days_since_j2000
from world.orbit import State


def sun_direction_eci(dt: datetime) -> tuple[float, float, float]:
    """Unit vector pointing from Earth toward the Sun in ECI.

    Uses the Astronomical Almanac low-precision solar coordinates.
    """
    d = days_since_j2000(dt)

    # Mean longitude (L, deg) & mean anomaly (g, rad) of the Sun
    mean_lon_deg = (280.460 + 0.9856474 * d) % 360.0
    mean_anom = math.radians((357.528 + 0.9856003 * d) % 360.0)

    # Ecliptic longitude adjusted for Earth's elliptical orbit
    ecl_lon = math.radians(
        mean_lon_deg + 1.915 * math.sin(mean_anom) + 0.020 * math.sin(2.0 * mean_anom)
    )

    # Obliquity of the ecliptic (Earth's ~23.44 deg axial tilt)
    obliquity = math.radians(23.439 - 0.0000004 * d)

    cos_lon = math.cos(ecl_lon)
    sin_lon = math.sin(ecl_lon)
    return (
        cos_lon,
        math.cos(obliquity) * sin_lon,
        math.sin(obliquity) * sin_lon,
    )


def is_in_eclipse(state: State, sun_dir: tuple[float, float, float]) -> bool:
    """Return True if inside Earth's cylindrical shadow."""
    sx, sy, sz = sun_dir

    # Projection of position onto the Earth->Sun line
    proj = state.x * sx + state.y * sy + state.z * sz
    if proj >= 0.0:
        return False  # day side (in front of Earth)

    # Squared perpendicular distance from the Earth-Sun line
    r_sq = state.x * state.x + state.y * state.y + state.z * state.z
    perp_sq = r_sq - proj * proj
    return perp_sq < R_EARTH * R_EARTH


def mean_sun_ra(dt: datetime) -> float:
    """Right ascension (rad) of the mean Sun, which defines mean local solar time."""
    return math.radians((280.460 + 0.9856474 * days_since_j2000(dt)) % 360.0)
