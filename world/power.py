"""Spacecraft electrical power system: solar arrays, battery SoC, & loads."""

import math
from dataclasses import dataclass

from world.orbit import State


@dataclass(frozen=True, slots=True)
class PowerConfig:
    """Power subsystem parameters."""

    peak_array_w: float = 530.0  # 1.9m^2 top-deck cells facing sun
    battery_capacity_j: float = 1_000.0 * 3_600.0  # 1.0 kWh = 3.6 MJ
    bus_load_w: float = 60.0  # nominal avionics + comms bus load (spacecraft.toml)
    battery_heater_w: float = 15.0  # battery heater power when on
    tank_heater_w: float = 10.0  # propellant tank heater power when on


@dataclass(frozen=True, slots=True)
class PowerState:
    """Instantaneous electrical state of the spacecraft."""

    battery_energy_j: float
    array_power_w: float = 0.0
    load_power_w: float = 0.0
    shunted_power_w: float = 0.0  # excess solar power dumped when battery is full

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
) -> PowerState:
    """Advance battery energy by dt seconds under array generation & active loads."""
    load_w = config.bus_load_w
    if battery_heater_on:
        load_w += config.battery_heater_w
    if tank_heater_on:
        load_w += config.tank_heater_w

    raw_energy = power.battery_energy_j + (array_w - load_w) * dt
    shunted_w = 0.0

    if raw_energy > config.battery_capacity_j:
        shunted_w = (raw_energy - config.battery_capacity_j) / dt
        new_energy = config.battery_capacity_j
    elif raw_energy < 0.0:
        new_energy = 0.0
    else:
        new_energy = raw_energy

    return PowerState(
        battery_energy_j=new_energy,
        array_power_w=array_w,
        load_power_w=load_w,
        shunted_power_w=shunted_w,
    )
