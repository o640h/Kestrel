"""Lumped-node spacecraft thermal model (single-node and 4-node bus)."""

from dataclasses import dataclass

from world.constants import R_EARTH

SIGMA = 5.670374419e-8  # Stefan-Boltzmann constant (W / (m^2 * K^4))
ZERO_C_K = 273.15
SOLAR_CONSTANT_W_M2 = 1361.0
EARTH_IR_W_M2 = 237.0
EARTH_ALBEDO = 0.30


def earth_view_factor(altitude_m: float) -> float:
    """View factor from a nadir-facing flat plate to Earth's disc at altitude_m."""
    ratio = R_EARTH / (R_EARTH + max(0.0, altitude_m))
    return ratio * ratio


EARTH_VIEW_FACTOR = earth_view_factor(525_000.0)  # ~0.854 at 525 km


def c_to_k(temp_c: float) -> float:
    return temp_c + ZERO_C_K


def k_to_c(temp_k: float) -> float:
    return temp_k - ZERO_C_K


def radiated_power_w(temp_k: float, eps_area_m2: float) -> float:
    """Thermal power radiated to deep space (W) via Stefan-Boltzmann."""
    return eps_area_m2 * SIGMA * (temp_k**4)


def steady_state_temp_k(q_in_w: float, eps_area_m2: float) -> float:
    """Analytic equilibrium temperature (K) where heat in == heat radiated."""
    if q_in_w <= 0.0:
        return 0.0
    return (q_in_w / (eps_area_m2 * SIGMA)) ** 0.25


def step_node(
    temp_k: float,
    q_in_w: float,
    eps_area_m2: float,
    capacity_j_k: float,
    dt: float = 1.0,
) -> float:
    """Advance one lumped thermal node by dt seconds."""
    q_net = q_in_w - radiated_power_w(temp_k, eps_area_m2)
    return max(3.0, temp_k + (q_net / capacity_j_k) * dt)


@dataclass(frozen=True)
class ThermalConfig:
    """4-node lumped thermal parameters for Kestrel's 120 kg flat-wing bus."""

    # Thermal capacities m*c (J/K) — aligned with missions/spacecraft.toml
    bus_capacity_j_k: float = 65_000.0
    battery_capacity_j_k: float = 8_000.0
    panel_capacity_j_k: float = 12_600.0
    tank_capacity_j_k: float = 4_050.0

    # Effective radiating areas eps*A (m^2)
    bus_eps_area_m2: float = 0.20
    battery_eps_area_m2: float = 0.04
    panel_eps_area_m2: float = 2.67
    tank_eps_area_m2: float = 0.02

    # Conductive links to bus (W/K)
    g_bus_panel_w_k: float = 0.35
    g_bus_battery_w_k: float = 0.85
    g_bus_tank_w_k: float = 0.30

    # Panel optical & geometric properties (AZUR 3G30 front + 1.26 m^2 wing underside)
    panel_area_m2: float = 1.9
    panel_back_area_m2: float = 1.26
    panel_absorptivity: float = 0.91
    panel_back_ir_eps: float = 0.85
    panel_albedo_factor: float = 0.15
    bus_ir_eps_area_m2: float = 0.20


@dataclass(frozen=True)
class ThermalState:
    """Temperatures of the 4 spacecraft thermal nodes, stored in Kelvin."""

    bus_k: float = c_to_k(18.0)
    battery_k: float = c_to_k(6.0)
    panel_k: float = c_to_k(10.0)
    tank_k: float = c_to_k(10.0)

    @property
    def bus_c(self) -> float:
        return k_to_c(self.bus_k)

    @property
    def battery_c(self) -> float:
        return k_to_c(self.battery_k)

    @property
    def panel_c(self) -> float:
        return k_to_c(self.panel_k)

    @property
    def tank_c(self) -> float:
        return k_to_c(self.tank_k)


def step_thermal(
    state: ThermalState,
    config: ThermalConfig,
    deck_normal: tuple[float, float, float],
    sun_dir: tuple[float, float, float],
    in_eclipse: bool,
    array_power_w: float,
    bus_load_w: float,
    battery_heater_w: float = 0.0,
    tank_heater_w: float = 0.0,
    dt: float = 1.0,
    altitude_m: float = 525_000.0,
    shunted_power_w: float = 0.0,
    battery_loss_w: float = 0.0,
) -> ThermalState:
    """Advance the 4-node spacecraft thermal network by dt seconds."""
    view_factor = earth_view_factor(altitude_m)
    cos_angle = max(
        0.0,
        deck_normal[0] * sun_dir[0] + deck_normal[1] * sun_dir[1] + deck_normal[2] * sun_dir[2],
    )

    if in_eclipse:
        q_sun_panel = 0.0
        q_albedo_panel = 0.0
    else:
        # Subtract only electrical power actually drawn (shunted surplus stays as panel heat)
        used_array_w = max(0.0, array_power_w - shunted_power_w)
        q_sun_panel = max(
            0.0,
            config.panel_absorptivity * SOLAR_CONSTANT_W_M2 * config.panel_area_m2 * cos_angle
            - used_array_w,
        )
        # Earth albedo hits the nadir-facing wing underside (1.26 m^2)
        q_albedo_panel = (
            config.panel_albedo_factor
            * EARTH_ALBEDO
            * SOLAR_CONSTANT_W_M2
            * view_factor
            * config.panel_back_area_m2
            * cos_angle
        )

    # Earth IR hits the nadir-facing wing underside and bus belly
    q_ir_panel = config.panel_back_ir_eps * EARTH_IR_W_M2 * view_factor * config.panel_back_area_m2
    q_ir_bus = config.bus_ir_eps_area_m2 * EARTH_IR_W_M2 * view_factor

    # Conductive heat flow (positive = from bus into other node)
    q_bus_to_panel = config.g_bus_panel_w_k * (state.bus_k - state.panel_k)
    q_bus_to_battery = config.g_bus_battery_w_k * (state.bus_k - state.battery_k)
    q_bus_to_tank = config.g_bus_tank_w_k * (state.bus_k - state.tank_k)

    q_bus = bus_load_w + q_ir_bus - q_bus_to_panel - q_bus_to_battery - q_bus_to_tank
    q_battery = q_bus_to_battery + battery_heater_w + battery_loss_w
    q_panel = q_sun_panel + q_albedo_panel + q_ir_panel + q_bus_to_panel
    q_tank = q_bus_to_tank + tank_heater_w

    return ThermalState(
        bus_k=step_node(state.bus_k, q_bus, config.bus_eps_area_m2, config.bus_capacity_j_k, dt),
        battery_k=step_node(
            state.battery_k, q_battery, config.battery_eps_area_m2, config.battery_capacity_j_k, dt
        ),
        panel_k=step_node(
            state.panel_k, q_panel, config.panel_eps_area_m2, config.panel_capacity_j_k, dt
        ),
        tank_k=step_node(
            state.tank_k, q_tank, config.tank_eps_area_m2, config.tank_capacity_j_k, dt
        ),
    )
