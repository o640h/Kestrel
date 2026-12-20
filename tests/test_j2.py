import math
from datetime import UTC, datetime, timedelta
from pathlib import Path

from world.constants import R_EARTH
from world.orbit import (
    circular_orbit_state,
    gravity_accel,
    j2_nodal_precession_rate,
    orbit_raan,
    rk4_step,
)
from world.sim import MissionConfig, Simulation
from world.sun import sun_direction_eci

SSO_MISSION = Path("missions/sso.toml")


def _signed_angle_diff(a: float, b: float) -> float:
    """Shortest signed angle (a -b) in [-pi, pi]."""
    return (a - b + math.pi) % (2.0 * math.pi) - math.pi


def test_j2_precession_matches_analytic_rate() -> None:
    """Measured RAAN drift under RK4 + J2 matches the analytic formula."""
    alt_m = 525_000.0
    inc_deg = 97.5
    state = circular_orbit_state(alt_m, inc_deg, raan_rad=0.0)
    raan0 = orbit_raan(state)

    # Propagate 2 days with dt = 10 s
    dt = 10.0
    duration_s = 2 * 86_400
    for _ in range(int(duration_s // dt)):
        state = rk4_step(state, dt, accel_fn=gravity_accel)

    measured_drift = _signed_angle_diff(orbit_raan(state), raan0)
    expected_drift = j2_nodal_precession_rate(R_EARTH + alt_m, inc_deg) * duration_s

    rel_error = abs(measured_drift - expected_drift) / abs(expected_drift)
    assert rel_error < 0.03


def test_sso_hold_1030_crossing_over_30_days() -> None:
    """525 km, 97.5 deg orbit keeps its 10:30 local-time crossing over 30 days."""
    cfg = MissionConfig.from_file(SSO_MISSION)
    sim = Simulation(cfg, mode="scenario")
    state = sim.state

    # Propagate 30 days at dt = 30 s (~86,400 steps)
    dt = 30.0
    days = 30
    total_s = days * 86_400
    for _ in range(int(total_s // dt)):
        state = rk4_step(state, dt, accel_fn=gravity_accel)

    end_utc = sim.utc + timedelta(seconds=total_s)
    sx, sy, _ = sun_direction_eci(end_utc)
    sun_ra = math.atan2(sy, sx)

    diff_deg = math.degrees(_signed_angle_diff(orbit_raan(state), sun_ra))
    ltan_hours = (12.0 + diff_deg / 15.0) % 24.0

    # Without J2 this drifts by ~2 hours in 30 days; with J2 it stays within ~15 min
    # (Equation of Time shifts the true Sun by up to ~15 min over a year)
    assert abs(ltan_hours - cfg.ltan_hours) < 0.25


def test_live_december_solstice_has_eclipses() -> None:
    """With J2 & 10:30 LTAN, LIVE mode near the December solstice still sees eclipses."""
    cfg = MissionConfig.from_file(SSO_MISSION)
    sim = Simulation(cfg, mode="live", start_utc=datetime(2026, 12, 20, 12, 0, 0, tzinfo=UTC))

    saw_sun = False
    saw_eclipse = False
    for _ in range(int(sim.period_s) // 60):
        sim.step(60)
        if sim.telemetry().in_eclipse:
            saw_eclipse = True
        else:
            saw_sun = True

    assert saw_sun and saw_eclipse
