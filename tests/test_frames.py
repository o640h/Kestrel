import math
from datetime import UTC, datetime, timedelta

import pytest
from skyfield.api import load, wgs84
from skyfield.positionlib import ICRF
from skyfield.units import Distance

from world.constants import R_EARTH, WGS84_F
from world.frames import (
    ecef_to_geodetic,
    eci_to_ecef,
    eci_to_geodetic,
    gmst_rad,
)
from world.orbit import State


def test_eci_to_ecef_rotates_westward() -> None:
    """Earth spinning 90 deg eastward shifts a fixed ECI point 90 deg westward."""
    ex, ey, ez = eci_to_ecef(R_EARTH, 0.0, 0.0, math.pi / 2.0)
    lat, lon, alt = ecef_to_geodetic(ex, ey, ez)
    assert lat == pytest.approx(0.0, abs=1e-9)
    assert lon == pytest.approx(-90.0, abs=1e-9)
    assert alt == pytest.approx(0.0, abs=1e-6)


def test_geodetic_equator_and_north_pole() -> None:
    """Points on the WGS84 equator and pole return 0 m altitude."""
    lat_eq, lon_eq, alt_eq = ecef_to_geodetic(R_EARTH, 0.0, 0.0)
    assert lat_eq == pytest.approx(0.0, abs=1e-9)
    assert lon_eq == pytest.approx(0.0, abs=1e-9)
    assert alt_eq == pytest.approx(0.0, abs=1e-6)

    r_polar = R_EARTH * (1.0 - WGS84_F)
    lat_np, _, alt_np = ecef_to_geodetic(0.0, 0.0, r_polar)
    assert lat_np == pytest.approx(90.0, abs=1e-9)
    assert alt_np == pytest.approx(0.0, abs=1e-6)


def test_gmst_wraps_every_sidereal_day() -> None:
    """GMST advances by one full 2*pi rotation in 23h 56m 4.09s."""
    t0 = datetime(2026, 6, 21, 0, 0, 0, tzinfo=UTC)
    t1 = t0 + timedelta(hours=23, minutes=56, seconds=4.0905)
    diff = (gmst_rad(t1) - gmst_rad(t0) + math.pi) % (2.0 * math.pi) - math.pi
    assert abs(math.degrees(diff)) < 0.01


def test_eci_to_geodetic_mathes_skyfield() -> None:
    """Hand-coded ECI -> geodetic agrees with skyfield near J2000."""
    dt = datetime(2000, 6, 21, 12, 0, 0, tzinfo=UTC)
    state = State(x=4_500_000.0, y=3_200_000.0, z=4_200_000.0, vx=0.0, vy=0.0, vz=0.0)

    lat, lon, alt = eci_to_geodetic(state, dt)

    ts = load.timescale(builtin=True)
    t = ts.from_datetime(dt)
    pos = ICRF(Distance(m=[state.x, state.y, state.z]).au, t=t, center=399)
    gp = wgs84.geographic_position_of(pos)

    assert lat == pytest.approx(gp.latitude.degrees, abs=0.05)
    assert lon == pytest.approx(gp.longitude.degrees, abs=0.05)
    assert alt == pytest.approx(gp.elevation.m, abs=50.0)
