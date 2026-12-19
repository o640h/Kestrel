"""Two-body orbital mechanics & fixed-step RK4 integration (ECI frame)."""

import math
from collections.abc import Callable
from typing import NamedTuple

from world.constants import MU_EARTH, R_EARTH

type AccelFn = Callable[[float, float, float], tuple[float, float, float]]


class State(NamedTuple):
    """Spacecraft state vector in ECI: position (m) & velocity (m/s)."""

    x: float
    y: float
    z: float
    vx: float
    vy: float
    vz: float


def two_body_accel(x: float, y: float, z: float) -> tuple[float, float, float]:
    """Gravitational acceleration vector a = -mu * r / |r|^3 (m/s^2)."""
    r = math.sqrt(x * x + y * y + z * z)
    factor = -MU_EARTH / (r * r * r)
    return (factor * x, factor * y, factor * z)


def specific_energy(state: State) -> float:
    """Specific orbital energy eps = v^2 / 2 - mu / r (J/kg)."""
    r = math.sqrt(state.x * state.x + state.y * state.y + state.z * state.z)
    v_sq = state.vx * state.vx + state.vy * state.vy + state.vz * state.vz
    return 0.5 * v_sq - MU_EARTH / r


def orbital_period(semi_major_axis: float) -> float:
    """Keplerian orbital period T = 2 * pi * sqrt(a^3 / mu) (s)."""
    return 2.0 * math.pi * math.sqrt(semi_major_axis**3 / MU_EARTH)


def circular_orbit_state(
    altitude_m: float, inclination_deg: float, arg_lat_rad: float = 0.0
) -> State:
    """Initial ECI state for a circular orbit at arugment of latitude u."""
    r = R_EARTH + altitude_m
    v = math.sqrt(MU_EARTH / r)
    inc = math.radians(inclination_deg)

    cos_u = math.cos(arg_lat_rad)
    sin_u = math.sin(arg_lat_rad)
    cos_i = math.cos(inc)
    sin_i = math.sin(inc)

    return State(
        x=r * cos_u,
        y=r * sin_u * cos_i,
        z=r * sin_u * sin_i,
        vx=-v * sin_u,
        vy=v * cos_u * cos_i,
        vz=v * cos_u * sin_i,
    )


def _deriv(state: State, accel_fn: AccelFn) -> State:
    """Time derivative of state: d(r)/dt = v, d(v)/dt = a(r)."""
    ax, ay, az = accel_fn(state.x, state.y, state.z)
    return State(state.vx, state.vy, state.vz, ax, ay, az)


def _add_scaled(state: State, deriv: State, scale: float) -> State:
    """Return state + scale * deriv."""
    return State(
        state.x + scale * deriv.x,
        state.y + scale * deriv.y,
        state.z + scale * deriv.z,
        state.vx + scale * deriv.vx,
        state.vy + scale * deriv.vy,
        state.vz + scale * deriv.vz,
    )


def rk4_step(state: State, dt: float, accel_fn: AccelFn = two_body_accel) -> State:
    """Advance state by a fixed timestamp dt (s) using 4th-order Runge-Kutta."""
    half_dt = 0.5 * dt

    k1 = _deriv(state, accel_fn)
    k2 = _deriv(_add_scaled(state, k1, half_dt), accel_fn)
    k3 = _deriv(_add_scaled(state, k2, half_dt), accel_fn)
    k4 = _deriv(_add_scaled(state, k3, dt), accel_fn)

    dt6 = dt / 6.0
    return State(
        state.x + dt6 * (k1.x + 2.0 * k2.x + 2.0 * k3.x + k4.x),
        state.y + dt6 * (k1.y + 2.0 * k2.y + 2.0 * k3.y + k4.y),
        state.z + dt6 * (k1.z + 2.0 * k2.z + 2.0 * k3.z + k4.z),
        state.vx + dt6 * (k1.vx + 2.0 * k2.vx + 2.0 * k3.vx + k4.vx),
        state.vy + dt6 * (k1.vy + 2.0 * k2.vy + 2.0 * k3.vy + k4.vy),
        state.vz + dt6 * (k1.vz + 2.0 * k2.vz + 2.0 * k3.vz + k4.vz),
    )
