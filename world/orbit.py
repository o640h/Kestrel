"""Orbital mechanics (two-body + J2) & fixed-step RK4 integration (ECI frame)."""

import math
from collections.abc import Callable
from typing import NamedTuple

from world.constants import J2_EARTH, MU_EARTH, R_EARTH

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


def j2_accel(x: float, y: float, z: float) -> tuple[float, float, float]:
    """J2 perturbation acceleration from Earth's equatorial bulge (m/s^2)."""
    r_sq = x * x + y * y + z * z
    r = math.sqrt(r_sq)
    z_factor = 5.0 * (z * z) / r_sq
    coeff = -1.5 * J2_EARTH * MU_EARTH * (R_EARTH * R_EARTH) / (r_sq * r_sq * r)
    return (
        coeff * x * (1.0 - z_factor),
        coeff * y * (1.0 - z_factor),
        coeff * z * (3.0 - z_factor),
    )


def gravity_accel(x: float, y: float, z: float) -> tuple[float, float, float]:
    """Combined two-body + J2 gravitational acceleration (m/s^2)."""
    ax0, ay0, az0 = two_body_accel(x, y, z)
    ax1, ay1, az1 = j2_accel(x, y, z)
    return (ax0 + ax1, ay0 + ay1, az0 + az1)


def specific_energy(state: State) -> float:
    """Specific orbital energy eps = v^2 / 2 - mu / r (J/kg)."""
    r = math.sqrt(state.x * state.x + state.y * state.y + state.z * state.z)
    v_sq = state.vx * state.vx + state.vy * state.vy + state.vz * state.vz
    return 0.5 * v_sq - MU_EARTH / r


def orbital_period(semi_major_axis: float) -> float:
    """Keplerian orbital period T = 2 * pi * sqrt(a^3 / mu) (s)."""
    return 2.0 * math.pi * math.sqrt(semi_major_axis**3 / MU_EARTH)


def j2_nodal_precession_rate(semi_major_axis: float, inclination_deg: float) -> float:
    """Analytic secular J2 nodal precession rate d(RAAN)/dt (rad/s)."""
    n = 2.0 * math.pi / orbital_period(semi_major_axis)
    inc = math.radians(inclination_deg)
    return -1.5 * n * J2_EARTH * ((R_EARTH / semi_major_axis) ** 2) * math.cos(inc)


def j2_arg_lat_rate(semi_major_axis: float, inclination_deg: float) -> float:
    """Mean rate of the argument of latitude for a circular orbit under J2 (rad/s)."""
    n = 2.0 * math.pi / orbital_period(semi_major_axis)
    cos_i = math.cos(math.radians(inclination_deg))
    k = 1.5 * J2_EARTH * (R_EARTH / semi_major_axis) ** 2
    return n * (1.0 + k * (4.0 * cos_i * cos_i - 1.0))


def orbit_raan(state: State) -> float:
    """Instantaneous Right Ascension of the Ascending Node in [0, 2*pi) from h = cross(r, v)."""
    hx = state.y * state.vz - state.z * state.vy
    hy = state.z * state.vx - state.x * state.vz
    # Node vector n = cross(z_hat, h) = (-hy, hx, 0) points toward the ascending node
    return math.atan2(hx, -hy) % (2.0 * math.pi)


def circular_orbit_state(
    altitude_m: float, inclination_deg: float, arg_lat_rad: float = 0.0, raan_rad: float = 0.0
) -> State:
    """ECI state for a circular orbit at argument of latitude u and RAAN Omega (rad)."""
    r = R_EARTH + altitude_m
    v = math.sqrt(MU_EARTH / r)
    inc = math.radians(inclination_deg)

    cos_u = math.cos(arg_lat_rad)
    sin_u = math.sin(arg_lat_rad)
    cos_i = math.cos(inc)
    sin_i = math.sin(inc)
    cos_o = math.cos(raan_rad)
    sin_o = math.sin(raan_rad)

    # Position & velocity in the unrotated (RAAN = 0) orbit frame
    x0 = r * cos_u
    y0 = r * sin_u * cos_i
    z0 = r * sin_u * sin_i
    vx0 = -v * sin_u
    vy0 = v * cos_u * cos_i
    vz0 = v * cos_u * sin_i

    # Rotate around +z by RAAN
    return State(
        x=cos_o * x0 - sin_o * y0,
        y=sin_o * x0 + cos_o * y0,
        z=z0,
        vx=cos_o * vx0 - sin_o * vy0,
        vy=sin_o * vx0 + cos_o * vy0,
        vz=vz0,
    )


def j2_circular_orbit_state(
    altitude_m: float, inclination_deg: float, arg_lat_rad: float = 0.0, raan_rad: float = 0.0
) -> State:
    """ECI state for a mean circular orbit under J2 (first_order short-period terms)."""
    a = R_EARTH + altitude_m
    v = math.sqrt(MU_EARTH / a)
    inc = math.radians(inclination_deg)
    cos_i, sin_i = math.cos(inc), math.sin(inc)
    sin_2u, cos_2u = math.sin(2.0 * arg_lat_rad), math.cos(2.0 * arg_lat_rad)
    g = J2_EARTH * (R_EARTH / a) ** 2
    bulge = 3.0 * cos_i * cos_i - 1.0

    # Mean -> osculating: radius, angles, then radial & along-track velocity
    r = a * (1.0 - 0.75 * g * bulge + 0.25 * g * sin_i * sin_i * cos_2u)
    u = arg_lat_rad - 0.125 * g * (7.0 * cos_i * cos_i - 1.0) * sin_2u
    raan = raan_rad + 0.75 * g * cos_i * sin_2u
    inc += 0.75 * g * cos_i * sin_i * cos_2u
    v_radial = -0.5 * g * v * sin_i * sin_i * sin_2u
    v_along = v * (1.0 + 0.5 * g * (sin_i * sin_i * cos_2u + 1.5 * bulge))

    cos_u, sin_u = math.cos(u), math.sin(u)
    cos_o, sin_o = math.cos(raan), math.sin(raan)
    cos_i, sin_i = math.cos(inc), math.sin(inc)

    # Unit vectors in ECI: outward (r) & along-track (t)
    rx = cos_o * cos_u - sin_o * sin_u * cos_i
    ry = sin_o * cos_u + cos_o * sin_u * cos_i
    rz = sin_u * sin_i
    tx = -cos_o * sin_u - sin_o * cos_u * cos_i
    ty = -sin_o * sin_u + cos_o * cos_u * cos_i
    tz = cos_u * sin_i

    return State(
        x=r * rx,
        y=r * ry,
        z=r * rz,
        vx=v_radial * rx + v_along * tx,
        vy=v_radial * ry + v_along * ty,
        vz=v_radial * rz + v_along * tz,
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


def rk4_step(state: State, dt: float, accel_fn: AccelFn) -> State:
    """Advance state by a fixed timestep dt (s) using 4th-order Runge-Kutta."""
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
