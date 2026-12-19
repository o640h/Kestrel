import math
from datetime import UTC, datetime
from typing import Any

import pytest
from skyfield.api import Loader

from world.constants import R_EARTH
from world.orbit import State
from world.sun import is_in_eclipse, sun_direction_eci


def test_sun_direction_is_unit_vector() -> None:
    """sun_direction_eci returns a vector of length 1."""
    dt = datetime(2026, 6, 21, 12, 0, 0, tzinfo=UTC)
    sx, sy, sz = sun_direction_eci(dt)
    assert math.sqrt(sx * sx + sy * sy + sz * sz) == pytest.approx(1.0, abs=1e-12)


def test_cylindrical_eclipse_geometry() -> None:
    """Check day side, deep shadow, & shadow-edge clearance."""
    sun_dir = (1.0, 0.0, 0.0)  # Sun along +x
    r = R_EARTH + 525_000.0

    # Directly between Earth & Sun -> sunlit
    day_side = State(x=r, y=0.0, z=0.0, vx=0.0, vy=0.0, vz=0.0)
    assert not is_in_eclipse(day_side, sun_dir)

    # Directly behind Earth -> eclipse
    deep_shadow = State(x=-r, y=0.0, z=0.0, vx=0.0, vy=0.0, vz=0.0)
    assert is_in_eclipse(deep_shadow, sun_dir)

    # Behind Earth, sideways distance > R_EARTH -> sunlit (peeking past Earth)
    just_outside = State(x=-r, y=R_EARTH + 1_000.0, z=0.0, vx=0.0, vy=0.0, vz=0.0)
    assert not is_in_eclipse(just_outside, sun_dir)

    # Behind Earth, sideways distance < R_EARTH -> eclipse
    just_inside = State(x=-r, y=R_EARTH - 1_000.0, z=0.0, vx=0.0, vy=0.0, vz=0.0)
    assert is_in_eclipse(just_inside, sun_dir)


@pytest.mark.parametrize(
    "dt",
    [
        datetime(2026, 3, 20, 12, 0, 0, tzinfo=UTC),  # March equinox
        datetime(2026, 6, 21, 12, 0, 0, tzinfo=UTC),  # June Solstice
        datetime(2026, 9, 22, 12, 0, 0, tzinfo=UTC),  # September equinox
        datetime(2026, 12, 21, 12, 0, 0, tzinfo=UTC),  # December solstice
    ],
)
def test_sun_direction_matches_skyfield(dt: datetime) -> None:
    """Hand-coded Sun direction matches JPL DE421 across all four seasons."""
    load = Loader(".cache/skyfield")
    ts = load.timescale(builtin=True)
    eph: Any = load("de421.bsp")

    # Skyfield unit vector from Earth to Sun in ICRF (J2000)
    t = ts.from_datetime(dt)
    vec = eph["earth"].at(t).observe(eph["sun"]).position.au
    norm = math.sqrt(vec[0] ** 2 + vec[1] ** 2 + vec[2] ** 2)
    ref = (vec[0] / norm, vec[1] / norm, vec[2] / norm)

    sx, sy, sz = sun_direction_eci(dt)
    dot = max(-1.0, min(1.0, sx * ref[0] + sy * ref[1] + sz * ref[2]))
    angle_deg = math.degrees(math.acos(dot))

    # ~0.36 deg comes from 26 years of axial precession (J2000 vs mean-of-date)
    assert angle_deg < 0.5
