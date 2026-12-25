import math
from datetime import UTC, datetime, timedelta
from pathlib import Path

from protocol.generated.packets import ActuatorCmd
from world.sim import MissionConfig, Simulation

SSO_MISSION = Path("missions/sso.toml")


def test_mission_config_loads_from_toml() -> None:
    """MissionConfig parses missions/sso.toml into SI units."""
    cfg = MissionConfig.from_file(SSO_MISSION)
    assert cfg.name == "kestrel"
    assert cfg.altitude_m == 525_000.0
    assert cfg.inclination_deg == 97.5


def test_live_restart_consistency() -> None:
    """Restarting LIVE 5 mins later places spacecraft 5 mins further along the same orbit."""
    cfg = MissionConfig.from_file(SSO_MISSION)
    t0 = datetime(2026, 6, 21, 12, 0, 0, tzinfo=UTC)

    # Run continuously for 5 mins with RK4
    continuous = Simulation(cfg, mode="live", start_utc=t0)
    continuous.step(300)

    # Fresh LIVE start 5 mins later
    restarted = Simulation(cfg, mode="live", start_utc=t0 + timedelta(seconds=300))

    pos_diff = math.sqrt(
        (continuous.state.x - restarted.state.x) ** 2
        + (continuous.state.y - restarted.state.y) ** 2
        + (continuous.state.z - restarted.state.z) ** 2
    )
    assert pos_diff < 5_000.0  # within 5 km (<1 s of travel; J2 short-periodic wobble)


def test_scenario_warp_is_deterministic() -> None:
    """Running 1,000 steps at 1x vs 1000x gives bit-for-bit identical results."""
    cfg = MissionConfig.from_file(SSO_MISSION)

    sim_1x = Simulation(cfg, mode="scenario")
    for _ in range(1000):
        sim_1x.step(1)

    sim_1000x = Simulation(cfg, mode="scenario")
    sim_1000x.step(1000)

    assert sim_1x.utc == sim_1000x.utc
    assert sim_1x.state == sim_1000x.state


def test_orbit_has_sunlight_and_eclipse() -> None:
    """Over one full orbit, spacecraft sees both sunlight and Earth's shadow."""
    cfg = MissionConfig.from_file(SSO_MISSION)
    sim = Simulation(cfg, mode="scenario", start_utc=datetime(2026, 3, 20, 12, 0, 0, tzinfo=UTC))

    saw_sun = False
    saw_eclipse = False
    for _ in range(int(sim.period_s) // 60):
        sim.step(60)
        if sim.telemetry().in_eclipse:
            saw_eclipse = True
        else:
            saw_sun = True

    assert saw_sun and saw_eclipse


def test_live_restart_matches_continuous_run_over_a_day() -> None:
    """A LIVE restart a day later lands within 5 km, wherever the run began."""
    cfg = MissionConfig.from_file(SSO_MISSION)
    t0 = datetime(2026, 6, 21, 12, 0, 0, tzinfo=UTC)
    for offset_s in (0, 700, 1400):
        start = t0 + timedelta(seconds=offset_s)
        continuous = Simulation(cfg, mode="live", start_utc=start)
        continuous.step(86_400)
        restarted = Simulation(cfg, mode="live", start_utc=start + timedelta(days=1))
        assert math.dist(continuous.state[:3], restarted.state[:3]) < 5_000.0


def test_simulation_applies_heater_commands() -> None:
    """Simulation.step draws heater power from the latest ActuatorCmd."""
    cfg = MissionConfig.from_file(SSO_MISSION)
    sim = Simulation(cfg, mode="scenario")
    sim.step(1)
    assert sim.power.load_power_w == 60.0

    sim.last_cmd = ActuatorCmd(tick=sim.tick, battery_heater_on=1, tank_heater_on=1)
    sim.step(1)
    assert sim.power.load_power_w == 85.0


def test_simulation_steps_thermal_with_heaters() -> None:
    """Simulation.step advances thermal nodes and warms battery/tank when heaters are commanded."""
    cfg = MissionConfig.from_file(SSO_MISSION)
    cold = Simulation(cfg, mode="scenario")
    warm = Simulation(cfg, mode="scenario")
    warm.last_cmd = ActuatorCmd(tick=0, battery_heater_on=1, tank_heater_on=1)

    cold.step(600)
    warm.step(600)

    assert warm.thermal.battery_c > cold.thermal.battery_c + 0.5
    assert warm.thermal.tank_c > cold.thermal.tank_c + 0.2
