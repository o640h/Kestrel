import math
from pathlib import Path

import pytest

from world.power import PowerConfig, PowerState, nadir_deck_normal, solar_array_power, step_power
from world.sim import MissionConfig, Simulation
from world.sun import is_in_eclipse, sun_direction_eci

SSO_MISSION = Path("missions/sso.toml")


def test_solar_array_cosine_law_and_eclipse() -> None:
    """Array output follows peak * cos(angle), and is 0 in eclipse or when back-lit."""
    sun = (1.0, 0.0, 0.0)
    assert solar_array_power((1.0, 0.0, 0.0), sun, False, 530.0) == pytest.approx(530.0)
    assert solar_array_power((0.5, math.sqrt(3) / 2, 0.0), sun, False, 530.0) == pytest.approx(
        265.0
    )
    assert solar_array_power((-0.2, 0.98, 0.0), sun, False, 530.0) == 0.0  # back-lit
    assert solar_array_power((1.0, 0.0, 0.0), sun, True, 530.0) == 0.0  # eclipse


def test_energy_balances_over_one_orbit() -> None:
    """Over one full 525 km orbit: in == out + delta_stored + shunted + battery losses."""
    cfg = MissionConfig.from_file(SSO_MISSION)
    sim = Simulation(cfg, mode="scenario")
    pcfg = PowerConfig()
    power = PowerState(battery_energy_j=0.75 * pcfg.battery_capacity_j)
    start_energy = power.battery_energy_j

    energy_in = 0.0
    energy_out = 0.0
    energy_shunted = 0.0
    energy_lost = 0.0

    steps = int(sim.period_s)
    for _ in range(steps):
        sun_dir = sun_direction_eci(sim.utc)
        eclipsed = is_in_eclipse(sim.state, sun_dir)
        array_w = solar_array_power(
            nadir_deck_normal(sim.state), sun_dir, eclipsed, pcfg.effective_peak_array_w
        )
        power = step_power(
            power, pcfg, array_w=array_w, battery_heater_on=eclipsed, tank_heater_on=False, dt=1.0
        )
        energy_in += power.array_power_w * 1.0
        energy_out += power.load_power_w * 1.0
        energy_shunted += power.shunted_power_w * 1.0
        energy_lost += power.loss_power_w * 1.0
        sim.step(1)

    delta_stored = power.battery_energy_j - start_energy
    assert energy_lost > 0.0
    assert energy_in == pytest.approx(
        energy_out + delta_stored + energy_shunted + energy_lost, abs=1e-6
    )

    # Sanity check against spec: warm flat deck in 10:30 SSO averages ~149 W
    avg_array_w = energy_in / steps
    assert 135.0 < avg_array_w < 165.0


def test_full_battery_shunts_excess_power() -> None:
    """Starting near 99% in full sun fills the battery and shunts surplus while conserving energy."""
    pcfg = PowerConfig()
    power = PowerState(battery_energy_j=0.99 * pcfg.battery_capacity_j)
    start_energy = power.battery_energy_j

    energy_in = 0.0
    energy_out = 0.0
    energy_shunted = 0.0
    energy_lost = 0.0

    for _ in range(200):
        power = step_power(
            power,
            pcfg,
            array_w=pcfg.effective_peak_array_w,
            battery_heater_on=False,
            tank_heater_on=False,
            dt=1.0,
        )
        energy_in += power.array_power_w
        energy_out += power.load_power_w
        energy_shunted += power.shunted_power_w
        energy_lost += power.loss_power_w

    delta_stored = power.battery_energy_j - start_energy
    assert power.battery_energy_j == pytest.approx(pcfg.battery_capacity_j)
    assert energy_shunted > 0.0
    assert energy_lost > 0.0
    assert energy_in == pytest.approx(
        energy_out + delta_stored + energy_shunted + energy_lost, abs=1e-6
    )
