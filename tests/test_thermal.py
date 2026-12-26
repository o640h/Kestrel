import tomllib
from pathlib import Path

import pytest

from world.power import PowerConfig, nadir_deck_normal, solar_array_power
from world.sim import MissionConfig, Simulation
from world.sun import is_in_eclipse, sun_direction_eci
from world.thermal import (
    EARTH_IR_W_M2,
    EARTH_VIEW_FACTOR,
    SOLAR_CONSTANT_W_M2,
    ThermalConfig,
    ThermalState,
    c_to_k,
    steady_state_temp_k,
    step_node,
    step_thermal,
)

SSO_MISSION = Path("missions/sso.toml")


def test_single_node_matches_analytic_steady_state() -> None:
    """Single node settles to (Q_in / (eps * sigma * A))^(1/4) in full Sun & full eclipse."""
    eps_area = 1.0
    capacity = 1_000.0

    # Full Sun: absorbed sunlight + Earth IR
    q_sun = 0.80 * SOLAR_CONSTANT_W_M2 * 1.0 + 0.80 * EARTH_IR_W_M2 * EARTH_VIEW_FACTOR * 1.0
    t_sun = c_to_k(0.0)
    for _ in range(30_000):
        t_sun = step_node(t_sun, q_sun, eps_area, capacity, dt=1.0)
    assert t_sun == pytest.approx(steady_state_temp_k(q_sun, eps_area), abs=0.1)

    # Full eclipse: Earth IR only
    q_eclipse = 0.80 * EARTH_IR_W_M2 * EARTH_VIEW_FACTOR * 1.0
    t_ecl = c_to_k(20.0)
    for _ in range(30_000):
        t_ecl = step_node(t_ecl, q_eclipse, eps_area, capacity, dt=1.0)
    assert t_ecl == pytest.approx(steady_state_temp_k(q_eclipse, eps_area), abs=0.1)


def test_four_node_orbit_behaviour() -> None:
    """Over 5 orbits, panels swing widely, bus stays warm, & unheated battery drifts cold."""
    cfg = MissionConfig.from_file(SSO_MISSION)
    sim = Simulation(cfg, mode="scenario")
    tcfg = ThermalConfig()
    thermal = ThermalState()

    steps_per_orbit = int(sim.period_s)
    panel_min_c = 999.0
    panel_max_c = -999.0

    for orbit in range(5):
        for _ in range(steps_per_orbit):
            sun_dir = sun_direction_eci(sim.utc)
            eclipsed = is_in_eclipse(sim.state, sun_dir)
            normal = nadir_deck_normal(sim.state)
            array_w = solar_array_power(normal, sun_dir, eclipsed, 530.0)
            thermal = step_thermal(
                thermal,
                tcfg,
                deck_normal=normal,
                sun_dir=sun_dir,
                in_eclipse=eclipsed,
                array_power_w=array_w,
                bus_load_w=60.0,
                dt=1.0,
            )
            if orbit == 4:
                panel_min_c = min(panel_min_c, thermal.panel_c)
                panel_max_c = max(panel_max_c, thermal.panel_c)
            sim.step()

    assert panel_max_c - panel_min_c > 50.0  # panels swing strongly Sun <--> eclipse
    assert 10.0 < thermal.bus_c < 30.0  # bus stays comfortably warm
    assert thermal.battery_c < 4.0  # unheated battery gets cold enough to need its heater


def test_heaters_warm_battery_and_tank() -> None:
    """Turning battery & tank heaters on warms both nodes above the unheated baseline."""
    tcfg = ThermalConfig()
    cold = ThermalState()
    warm = ThermalState()
    normal = (0.0, 0.0, 1.0)
    sun = (0.0, 0.0, -1.0)  # eclipse

    for _ in range(1_000):
        cold = step_thermal(cold, tcfg, normal, sun, True, 0.0, 60.0, 0.0, 0.0, dt=1.0)
        warm = step_thermal(warm, tcfg, normal, sun, True, 0.0, 60.0, 15.0, 10.0, dt=1.0)

    assert warm.battery_c > cold.battery_c + 1.0
    assert warm.tank_c > cold.tank_c + 0.5


def test_shunted_power_stays_as_panel_heat() -> None:
    """When the battery is full & power is shunted, that surplus heats the panels."""
    tcfg = ThermalConfig()
    normal = (1.0, 0.0, 0.0)
    sun = (1.0, 0.0, 0.0)  # full Sun

    charging = ThermalState()
    shunting = ThermalState()
    for _ in range(600):
        charging = step_thermal(
            charging, tcfg, normal, sun, False, 530.0, 60.0, shunted_power_w=0.0
        )
        shunting = step_thermal(
            shunting, tcfg, normal, sun, False, 530.0, 60.0, shunted_power_w=470.0
        )

    assert shunting.panel_c > charging.panel_c + 10.0


def test_battery_losses_warm_battery() -> None:
    """Charge/discharge conversion losses warm the battery node."""
    tcfg = ThermalConfig()
    normal = (0.0, 0.0, 1.0)
    sun = (0.0, 0.0, -1.0)

    no_loss = ThermalState()
    with_loss = ThermalState()
    for _ in range(1_000):
        no_loss = step_thermal(no_loss, tcfg, normal, sun, True, 0.0, 60.0, battery_loss_w=0.0)
        with_loss = step_thermal(with_loss, tcfg, normal, sun, True, 0.0, 60.0, battery_loss_w=5.0)

    assert with_loss.battery_c > no_loss.battery_c + 0.4


def test_configs_match_spacecraft_spec() -> None:
    """PowerConfig & ThermalConfig defaults stay aligned with missions/spacecraft.toml."""
    with Path("missions/spacecraft.toml").open("rb") as f:
        spec = tomllib.load(f)

    pcfg = PowerConfig()
    p = spec["power"]
    assert pcfg.peak_array_w == p["array_peak_bol_w"]
    assert pcfg.array_hot_factor == p["array_hot_factor_frac"]
    assert pcfg.battery_capacity_j == p["battery_capacity_j"]
    assert pcfg.charge_efficiency == p["battery_charge_efficiency_frac"]
    assert pcfg.discharge_efficiency == p["battery_discharge_efficiency_frac"]
    assert pcfg.bus_load_w == p["bus_load_w"]
    assert pcfg.x_band_load_w == p["x_band_load_w"]
    assert pcfg.x_band_rf_w == spec["comms"]["x_band_tx_rf_w"]
    assert pcfg.battery_heater_w == p["battery_heater_w"]
    assert pcfg.tank_heater_w == p["tank_heater_w"]

    tcfg = ThermalConfig()
    th = spec["thermal"]
    assert tcfg.bus_capacity_j_k == th["bus_capacity_j_k"]
    assert tcfg.battery_capacity_j_k == th["battery_capacity_j_k"]
    assert tcfg.panel_capacity_j_k == th["panel_capacity_j_k"]
    assert tcfg.tank_capacity_j_k == th["tank_capacity_j_k"]
    assert tcfg.bus_eps_area_m2 == th["bus_eps_area_m2"]
    assert tcfg.battery_eps_area_m2 == th["battery_eps_area_m2"]
    assert tcfg.panel_eps_area_m2 == th["panel_eps_area_m2"]
    assert tcfg.tank_eps_area_m2 == th["tank_eps_area_m2"]
    assert tcfg.g_bus_panel_w_k == th["g_bus_panel_w_k"]
    assert tcfg.g_bus_battery_w_k == th["g_bus_battery_w_k"]
    assert tcfg.g_bus_tank_w_k == th["g_bus_tank_w_k"]
    assert tcfg.panel_absorptivity == th["panel_absorptivity_ratio"]
    assert tcfg.panel_back_ir_eps == th["panel_back_emissivity_ratio"]
