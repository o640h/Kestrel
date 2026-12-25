import math
from datetime import UTC, datetime

import pytest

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


# Precomputed JPL DE421 ICRF (J2000) Earth-to-Sun unit vectors via Skyfield,
# saved here so tests run completely offline without downloading de421.bsp.
_DE421_SUN_REFS = [
    (
        datetime(2026, 3, 20, 12, 0, 0, tzinfo=UTC),  # March equinox
        (0.999965375872, -0.007633503291, -0.003313107957),
    ),
    (
        datetime(2026, 6, 21, 12, 0, 0, tzinfo=UTC),  # June solstice
        (0.003900983729, 0.917499378818, 0.397718081301),
    ),
    (
        datetime(2026, 9, 22, 12, 0, 0, tzinfo=UTC),  # September equinox
        (-0.999886641237, 0.013812618935, 0.005993015479),
    ),
    (
        datetime(2026, 12, 21, 12, 0, 0, tzinfo=UTC),  # December solstice
        (-0.013063821468, -0.917429755082, -0.397683267260),
    ),
]


@pytest.mark.parametrize(("dt", "ref"), _DE421_SUN_REFS)
def test_sun_direction_matches_skyfield(dt: datetime, ref: tuple[float, float, float]) -> None:
    """Hand-coded Sun direction matches JPL DE421 across all four seasons."""
    sx, sy, sz = sun_direction_eci(dt)
    dot = max(-1.0, min(1.0, sx * ref[0] + sy * ref[1] + sz * ref[2]))
    angle_deg = math.degrees(math.acos(dot))

    # ~0.36 deg comes from 26 years of axial precession (J2000 vs mean-of-date)
    assert angle_deg < 0.5
