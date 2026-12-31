import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from skyfield.api import Distance, load, wgs84
from skyfield.toposlib import ITRSPosition

from world.frames import ecef_to_geodetic, eci_to_ecef, gmst_rad
from world.orbit import State
from world.sim import MissionConfig, Simulation
from world.stations import GroundStation, geodetic_to_ecef, look_angles, predict_passes

SVALBARD = GroundStation("Svalbard", 78.2297, 15.4078, 458.0, 5.0, 10.0)
PUNTA_ARENAS = GroundStation("Punta Arenas", -53.1548, -70.9113, 37.0, 5.0, 10.0)


def test_geodetic_to_ecef_round_trips() -> None:
    """geodetic_to_ecef is the exact inverse of ecef_to_geodetic."""
    for lat, lon, alt in [(78.2297, 15.4078, 458.0), (-53.1548, -70.9113, 37.0), (0.0, 0.0, 0.0)]:
        x, y, z = geodetic_to_ecef(lat, lon, alt)
        lat2, lon2, alt2 = ecef_to_geodetic(x, y, z)
        assert lat2 == pytest.approx(lat, abs=1e-9)
        assert lon2 == pytest.approx(lon, abs=1e-9)
        assert alt2 == pytest.approx(alt, abs=1e-4)


def test_overhead_and_doppler_matches_range_rate_over_svalbard() -> None:
    """Check overhead geometry at pole AND non-polar Doppler against finite-difference range rate."""
    pole = GroundStation("Pole", 90.0, 0.0, 0.0)
    dt = datetime(2026, 6, 21, 12, 0, 0, tzinfo=UTC)
    r_pole = math.dist(geodetic_to_ecef(90.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    overhead = State(0.0, 0.0, r_pole + 525_000.0, 7_600.0, 0.0, 0.0)

    la = look_angles(overhead, dt, pole)
    assert la.elevation_deg == pytest.approx(90.0, abs=1e-3)
    assert la.range_m == pytest.approx(525_000.0, abs=10.0)
    assert abs(la.doppler_hz) < 1.0

    # Non-polar Doppler check: compare analytic range_rate_m_s to (r(t+1) - r(t-1)) / 2
    cfg = MissionConfig.from_file(Path("missions/sso.toml"))
    sim = Simulation(cfg, mode="scenario")
    sim.step(600)
    r_before = look_angles(sim.state, sim.utc, SVALBARD).range_m
    sim.step(1)
    mid = look_angles(sim.state, sim.utc, SVALBARD)
    sim.step(1)
    r_after = look_angles(sim.state, sim.utc, SVALBARD).range_m
    fd_rate = (r_after - r_before) / 2.0
    assert mid.range_rate_m_s == pytest.approx(fd_rate, abs=1.0)


def test_svalbard_passes_and_altaz_match_skyfield() -> None:
    """Elevation, azimuth, range, and 1 s AOS/LOS match Skyfield ITRSPosition.altaz()."""
    cfg = MissionConfig.from_file(Path("missions/sso.toml"))
    sim = Simulation(cfg, mode="scenario")
    start = sim.utc

    passes = predict_passes(
        sim.state, start, (SVALBARD, PUNTA_ARENAS), horizon_s=6 * 3_600, step_s=10
    )
    sval_passes = [p for p in passes if p.station == "Svalbard"]
    assert len(sval_passes) >= 2

    first = sval_passes[0]
    assert 120.0 < first.duration_s < 900.0

    ts = load.timescale(builtin=True)
    obs: Any = wgs84.latlon(SVALBARD.lat_deg, SVALBARD.lon_deg, elevation_m=SVALBARD.alt_m)

    # Compare AOS, midpoint, and LOS against Skyfield in the exact same ECEF/ITRS frame
    aos_s = int((first.aos_utc - start).total_seconds())
    los_s = int((first.los_utc - start).total_seconds())
    mid_s = (aos_s + los_s) // 2

    sim.step(aos_s - 1)
    assert not look_angles(sim.state, sim.utc, SVALBARD).in_s_band
    sim.step(1)
    assert look_angles(sim.state, sim.utc, SVALBARD).in_s_band

    sim.step(mid_s - aos_s)
    ours = look_angles(sim.state, sim.utc, SVALBARD)
    sat_ecef = eci_to_ecef(sim.state.x, sim.state.y, sim.state.z, gmst_rad(sim.utc))
    sat_sf: Any = ITRSPosition(Distance(m=sat_ecef))
    t = ts.from_datetime(sim.utc)
    alt, az, dist = (sat_sf - obs).at(t).altaz()

    assert ours.elevation_deg == pytest.approx(float(alt.degrees), abs=0.01)
    assert ours.azimuth_deg == pytest.approx(float(az.degrees), abs=0.01)
    assert ours.range_m == pytest.approx(float(dist.m), abs=1.0)

    sim.step(los_s - mid_s - 1)
    assert look_angles(sim.state, sim.utc, SVALBARD).in_s_band
    sim.step(1)
    assert not look_angles(sim.state, sim.utc, SVALBARD).in_s_band


def test_predict_passes_completes_pass_straddling_horizon() -> None:
    """A pass still in progress when horizon_s ends is propagated to LOS, not dropped."""
    cfg = MissionConfig.from_file(Path("missions/sso.toml"))
    sim = Simulation(cfg, mode="scenario")

    full = predict_passes(sim.state, sim.utc, (SVALBARD,), horizon_s=3 * 3_600, step_s=10)
    assert full
    first = full[0]
    mid_horizon = int(
        ((first.aos_utc + (first.los_utc - first.aos_utc) / 2) - sim.utc).total_seconds()
    )

    partial = predict_passes(sim.state, sim.utc, (SVALBARD,), horizon_s=mid_horizon, step_s=10)
    assert len(partial) == 1
    assert partial[0].aos_utc == first.aos_utc
    assert partial[0].los_utc == first.los_utc


def test_predicted_peak_is_the_true_highest_elevation() -> None:
    """Near overhead, elevation changes by degrees within one 10 s step."""
    cfg = MissionConfig.from_file(Path("missions/sso.toml"))
    start = datetime(2027, 1, 5, 12, 0, 0, tzinfo=UTC)
    sim = Simulation(cfg, mode="live", start_utc=start)
    coarse = predict_passes(sim.state, start, cfg.stations, horizon_s=86_400)
    fine = predict_passes(sim.state, start, cfg.stations, horizon_s=86_400, step_s=1)
    assert len(coarse) == len(fine) > 10
    for a, b in zip(coarse, fine, strict=True):
        assert a.max_elevation_deg == pytest.approx(b.max_elevation_deg, abs=0.01)
