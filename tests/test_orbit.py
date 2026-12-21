import math

import pytest

from world.constants import MU_EARTH, R_EARTH
from world.orbit import (
    circular_orbit_state,
    orbital_period,
    rk4_step,
    specific_energy,
    two_body_accel,
)

ALTITUDE_M = 525_000.0
INCLINATION_DEG = 97.5


def test_circular_orbit_specific_energy() -> None:
    """Specific energy of a circular orbit equals -mu / (2 * r)."""
    state = circular_orbit_state(ALTITUDE_M, INCLINATION_DEG)
    r = R_EARTH + ALTITUDE_M
    expected = -MU_EARTH / (2.0 * r)
    assert specific_energy(state) == pytest.approx(expected, rel=1e-12)


def test_circular_orbit_returns_after_one_period() -> None:
    """After one analytic period T = 2*pi*sqrt(a^3/mu), returns to start."""
    start = circular_orbit_state(ALTITUDE_M, INCLINATION_DEG)
    period = orbital_period(R_EARTH + ALTITUDE_M)

    # Step in fixed 1 s increments, then take the fractional remainder to land at exact T
    whole_seconds = int(period)
    remainder = period - whole_seconds

    state = start
    for _ in range(whole_seconds):
        state = rk4_step(state, 1.0, two_body_accel)
    state = rk4_step(state, remainder, two_body_accel)

    pos_error = math.sqrt(
        (state.x - start.x) ** 2 + (state.y - start.y) ** 2 + (state.z - start.z) ** 2
    )
    assert pos_error < 1.0  # within 1 metre after a ~43,000 km orbit


def test_energy_drift_over_1000_orbits() -> None:
    """Relative specific energy drift over 1,000 orbits stays tiny."""
    state = circular_orbit_state(ALTITUDE_M, INCLINATION_DEG)
    e0 = specific_energy(state)

    period = orbital_period(R_EARTH + ALTITUDE_M)
    total_steps = int(1000 * period)

    # Note: 1,000 orbits at dt=1 s is ~5.7M steps (~5-10 s in pure Python).
    # Stepping at dt=10 s checks the same 1,000 orbits <1 s and is a
    # stricter test of RK4's stability since error scales as dt^4.
    dt = 10.0
    for _ in range(int(total_steps / dt)):
        state = rk4_step(state, dt, two_body_accel)

    rel_drift = abs(specific_energy(state) - e0) / abs(e0)
    assert rel_drift < 1e-7
