"""Coordinate frame conversions: ECI -> ECEF -> WGS84 geodetic (lat, lon, alt)."""

import math
from datetime import UTC, datetime

from world.constants import R_EARTH, WGS84_E2
from world.orbit import State

# J2000.0 epoch: 2000-01-01 12:00:00 UTC (Julian Date 2451545)
J2000_UTC = datetime(2000, 1, 1, 12, 0, 0, tzinfo=UTC)
SECONDS_PER_DAY = 86_400.0


def days_since_j2000(dt: datetime) -> float:
    """Elapsed days (UT1/UTC approximation) since J2000.0."""
    return (dt - J2000_UTC).total_seconds() / SECONDS_PER_DAY


def gmst_rad(dt: datetime) -> float:
    """Greenwich Mean Sidereal time in radians [0, 2*pi).

    Angle from the ECI +x axis (vernal equinox) to the ECEF +x axis
    (Greenwich prime meridian) at UTC time dt.
    """
    d = days_since_j2000(dt)
    t = d / 36_525.0  # Julian centuries since J2000.0
    gmst_deg = 280.46061837 + 360.98564736629 * d + 0.000387933 * t * t - (t * t * t) / 38_710_000.0
    return math.radians(gmst_deg % 360.0)


def eci_to_ecef(x: float, y: float, z: float, gmst: float) -> tuple[float, float, float]:
    """Rotate a position vector from ECI to ECEF by GMST angle (rad)."""
    c = math.cos(gmst)
    s = math.sin(gmst)
    return (
        c * x + s * y,
        c * y - s * x,
        z,
    )


def ecef_to_geodetic(x: float, y: float, z: float) -> tuple[float, float, float]:
    """Convert ECEF (m) to WGS84 (latitude_deg, longitude_deg, altitude_m)."""
    lon = math.atan2(y, x)
    p = math.hypot(x, y)  # distance from Earth's spin axis

    # Initial latitude guess, then refine iteratively for the WGS84 ellipsoid
    lat = math.atan2(z, p * (1.0 - WGS84_E2))
    for _ in range(5):
        sin_lat = math.sin(lat)
        n = R_EARTH / math.sqrt(1.0 - WGS84_E2 * sin_lat * sin_lat)
        lat = math.atan2(z + WGS84_E2 * n * sin_lat, p)

    sin_lat = math.sin(lat)
    cos_lat = math.cos(lat)
    n = R_EARTH / math.sqrt(1.0 - WGS84_E2 * sin_lat * sin_lat)

    # Near the poles cos(lat) ~ 0, so compute altitude via z instead of p
    if abs(cos_lat) > 1e-10:
        alt = p / cos_lat - n
    else:
        alt = abs(z) / abs(sin_lat) - n * (1.0 - WGS84_E2)

    return (math.degrees(lat), math.degrees(lon), alt)


def eci_to_geodetic(state: State, dt: datetime) -> tuple[float, float, float]:
    """Convert an ECI State at UTC time dt to WGS84 (lat_deg, lon_deg, alt_m)."""
    gmst = gmst_rad(dt)
    ex, ey, ez = eci_to_ecef(state.x, state.y, state.z, gmst)
    return ecef_to_geodetic(ex, ey, ez)
