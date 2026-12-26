"""Spacecraft electrical power system: solar arrays, battery SoC, & loads."""

import math
from dataclasses import dataclass

from world.orbit import State


@dataclass(frozen=True, slots=True)
class PowerConfig:
    """Power subsystem parameters (aligned with missions/spacecraft.toml)."""

    peak_array_w: float = 530.0  # 1.9 m^2 top-deck cells facing sun at 28 C BOL
    array_hot_factor: float = 0.925  # warm-deck cell derating (~60 C)
    array_ageing_factor: float = 1.0  # 1.0 at BOL; ~0.90 at 5-year EOL
    battery_capacity_j: float = 1_000.0 * 3_600.0  # 1.0 kWh = 3.6 MJ
    charge_efficiency: float = 0.95  # Li-ion charging efficiency
    discharge_efficiency: float = 0.96  # Li-ion discharging efficiency
    bus_load_w: float = 60.0  # nominal avionics + comms bus load
    x_band_load_w: float = 25.0  # X-band downlink transmitter DC draw during pass
    x_band_rf_w: float = 2.0  # X-band RF power radiated out of the antenna
    battery_heater_w: float = 15.0  # battery heater power when on
    tank_heater_w: float = 10.0  # propellant tank heater power when on

    @property
    def effective_peak_array_w(self) -> float:
        """Effective peak array output (W) after thermal derating & ageing."""
        return self.peak_array_w * self.array_hot_factor * self.array_ageing_factor


@dataclass(frozen=True, slots=True)
class PowerState:
    """Instantaneous electrical state of the spacecraft."""

    battery_energy_j: float
    array_power_w: float = 0.0
    load_power_w: float = 0.0
    shunted_power_w: float = 0.0  # excess solar power dumped when battery is full
    loss_power_w: float = 0.0  # battery charge/discharge conversion losses (W)

    def soc(self, config: PowerConfig) -> float:
        """Battery state of charge in [0.0, 1.0]."""
        return self.battery_energy_j / config.battery_capacity_j


def nadir_deck_normal(state: State) -> tuple[float, float, float]:
    """Unit vector pointing straight away from Earth for flat nadir flight."""
    r = math.sqrt(state.x * state.x + state.y * state.y + state.z * state.z)
    return (state.x / r, state.y / r, state.z / r)


def solar_array_power(
    deck_normal: tuple[float, float, float],
    sun_dir: tuple[float, float, float],
    in_eclipse: bool,
    peak_array_w: float,
) -> float:
    """Solar array output (W) from cosine incidence law; 0 W in eclipse or backlit."""
    if in_eclipse:
        return 0.0

    cos_inc = (
        deck_normal[0] * sun_dir[0] + deck_normal[1] * sun_dir[1] + deck_normal[2] * sun_dir[2]
    )

    if cos_inc <= 0.0:
        return 0.0

    return peak_array_w * cos_inc


def step_power(
    power: PowerState,
    config: PowerConfig,
    array_w: float,
    battery_heater_on: bool,
    tank_heater_on: bool,
    dt: float,
    x_band_tx_on: bool = False,
) -> PowerState:
    """Advance battery energy by dt seconds under array generation & active loads."""
    load_w = config.bus_load_w
    if x_band_tx_on:
        load_w += config.x_band_load_w
    if battery_heater_on:
        load_w += config.battery_heater_w
    if tank_heater_on:
        load_w += config.tank_heater_w

    net_w = array_w - load_w
    shunted_w = 0.0
    loss_w = 0.0

    if net_w >= 0.0:
        room_j = config.battery_capacity_j - power.battery_energy_j
        max_in_j = room_j / config.charge_efficiency
        available_j = net_w * dt
        accepted_j = min(available_j, max_in_j)
        new_energy = min(
            config.battery_capacity_j,
            power.battery_energy_j + accepted_j * config.charge_efficiency,
        )
        loss_w = accepted_j * (1.0 - config.charge_efficiency) / dt
        shunted_w = (available_j - accepted_j) / dt
    else:
        need_w = -net_w
        draw_j = min(power.battery_energy_j, (need_w / config.discharge_efficiency) * dt)
        new_energy = power.battery_energy_j - draw_j
        loss_w = draw_j * (1.0 - config.discharge_efficiency) / dt

    return PowerState(
        battery_energy_j=new_energy,
        array_power_w=array_w,
        load_power_w=load_w,
        shunted_power_w=shunted_w,
        loss_power_w=loss_w,
    )
