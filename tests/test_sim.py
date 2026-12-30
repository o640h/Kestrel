import math
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from protocol.generated.packets import ActuatorCmd
from world.constants import R_EARTH
from world.power import nadir_deck_normal
from world.sim import MissionConfig, Simulation
from world.stations import look_angles
from world.sun import is_in_eclipse, sun_direction_eci
from world.thermal import (
    EARTH_ALBEDO,
    EARTH_IR_W_M2,
    SOLAR_CONSTANT_W_M2,
    earth_view_factor,
    radiated_power_w,
)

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


def test_radio_flags_follow_each_station_mask() -> None:
    """fsw is told S-band is on above 5 degrees and X-band above 10."""
    sim = Simulation(MissionConfig.from_file(SSO_MISSION), mode="scenario")
    seen: set[tuple[int, int]] = set()
    for _ in range(2 * round(sim.period_s)):
        sim.step(1)
        elevation = max(
            look_angles(sim.state, sim.utc, s).elevation_deg for s in sim.config.stations
        )
        flags = (sim.sense(sim.tick).s_band_on, sim.sense(sim.tick).x_band_on)
        assert flags == (int(elevation >= 5.0), int(elevation >= 10.0))
        seen.add(flags)
    assert seen == {(0, 0), (1, 0), (1, 1)}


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
        if not sim.sense(0).sun_visible:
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


def _stored_energy_j(sim: Simulation) -> float:
    """Heat held by the four thermal nodes, plus the energy in the battery."""
    cfg, temps = sim.thermal_config, sim.thermal
    return (
        cfg.bus_capacity_j_k * temps.bus_k
        + cfg.battery_capacity_j_k * temps.battery_k
        + cfg.panel_capacity_j_k * temps.panel_k
        + cfg.tank_capacity_j_k * temps.tank_k
        + sim.power.battery_energy_j
    )


def _radiated_w(sim: Simulation) -> float:
    """Heat radiated to space by all four nodes."""
    cfg, temps = sim.thermal_config, sim.thermal
    return (
        radiated_power_w(temps.bus_k, cfg.bus_eps_area_m2)
        + radiated_power_w(temps.battery_k, cfg.battery_eps_area_m2)
        + radiated_power_w(temps.panel_k, cfg.panel_eps_area_m2)
        + radiated_power_w(temps.tank_k, cfg.tank_eps_area_m2)
    )


def _absorbed_w(sim: Simulation) -> float:
    """Sunlight, albedo and Earth IR reaching the craft, worked out separately from step_thermal."""
    cfg = sim.thermal_config
    sun = sun_direction_eci(sim.utc)
    view = earth_view_factor(math.hypot(*sim.state[:3]) - R_EARTH)
    earth_ir = EARTH_IR_W_M2 * view
    absorbed = earth_ir * (cfg.panel_back_ir_eps * cfg.panel_back_area_m2 + cfg.bus_ir_eps_area_m2)
    if not is_in_eclipse(sim.state, sun):
        cos_angle = max(0.0, math.sumprod(nadir_deck_normal(sim.state), sun))
        sunlight = SOLAR_CONSTANT_W_M2 * cos_angle
        absorbed += cfg.panel_absorptivity * cfg.panel_area_m2 * sunlight
        absorbed += (
            cfg.panel_albedo_factor * EARTH_ALBEDO * view * cfg.panel_back_area_m2 * sunlight
        )
    return absorbed


def test_whole_craft_energy_balances_over_one_orbit() -> None:
    """Heat absorbed - radiated == change in stored heat + battery energy, with nothing lost."""
    sim = Simulation(MissionConfig.from_file(SSO_MISSION), mode="scenario")
    # Nearly full, so the orbit covers charging, shunting and discharging
    sim.power = replace(sim.power, battery_energy_j=0.99 * sim.power_config.battery_capacity_j)
    sim.last_cmd = ActuatorCmd(tick=0, battery_heater_on=1, tank_heater_on=1)

    start_j = _stored_energy_j(sim)
    net_heat_j = 0.0
    shunted_j = 0.0
    discharged = False
    for _ in range(int(sim.period_s)):
        net_heat_j -= _radiated_w(sim)  # each step radiates at its starting temperatures
        battery_before_j = sim.power.battery_energy_j
        sim.step(1)
        net_heat_j += _absorbed_w(sim)
        if sim.contact is not None and sim.contact.in_x_band:
            net_heat_j -= sim.power_config.x_band_rf_w  # RF radiated out of the antenna
        shunted_j += sim.power.shunted_power_w
        discharged = discharged or sim.power.battery_energy_j < battery_before_j

    assert shunted_j > 0.0
    assert discharged
    assert net_heat_j == pytest.approx(_stored_energy_j(sim) - start_j, abs=1e-3)


def test_simulation_loads_stations_and_draws_x_band_power_in_pass() -> None:
    """MissionConfig loads ground stations and Simulation adds 25 W X-band load during passes."""
    cfg = MissionConfig.from_file(SSO_MISSION)
    assert [s.name for s in cfg.stations] == ["Svalbard", "Punta Arenas"]

    sim = Simulation(cfg, mode="scenario")
    saw_x_band = False
    for _ in range(int(sim.period_s)):
        sim.step(1)
        if sim.contact is not None and sim.contact.in_x_band:
            assert sim.power.load_power_w == 85.0  # 60 W bus + 25 W X-band TX
            saw_x_band = True
            break
    assert saw_x_band
