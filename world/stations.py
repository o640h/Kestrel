"""Ground station geometry: ECEF -> ENU look angles, Doppler shift & pass prediction."""

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache

from world.constants import R_EARTH, WGS84_E2
from world.frames import eci_to_ecef, gmst_rad
from world.orbit import State, gravity_accel, rk4_step

OMEGA_EARTH_RAD_S = 7.2921150e-5  # Earth sidereal rotation rate (rad/s)
C_LIGHT_M_S = 299_792_458.0  # speed of light (m/s)
S_BAND_DOWNLINK_HZ = 2.25e9


@dataclass(frozen=True, slots=True)
class GroundStation:
    """Fixed Earth ground station loaded from a mission TOML file."""

    name: str
    lat_deg: float
    lon_deg: float
    alt_m: float = 0.0
    s_band_mask_deg: float = 5.0
    x_band_mask_deg: float = 10.0


@dataclass(frozen=True, slots=True)
class LookAngles:
    """Instantaneous geometry from a ground station to the spacecraft."""

    station: str
    elevation_deg: float
    azimuth_deg: float
    range_m: float
    range_rate_m_s: float
    doppler_hz: float
    in_s_band: bool
    in_x_band: bool


@dataclass(frozen=True, slots=True)
class PassWindow:
    """Predicted ground-station pass (AOS -> peak elevation -> LOS)."""

    station: str
    aos_utc: datetime
    los_utc: datetime
    max_elevation_deg: float

    @property
    def duration_s(self) -> float:
        return (self.los_utc - self.aos_utc).total_seconds()


def geodetic_to_ecef(
    lat_deg: float, lon_deg: float, alt_m: float = 0.0
) -> tuple[float, float, float]:
    """Convert WGS84 geodetic (lat_deg, lon_deg, alt_m) to ECEF (m)."""
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    sin_lat = math.sin(lat)
    cos_lat = math.cos(lat)
    n = R_EARTH / math.sqrt(1.0 - WGS84_E2 * sin_lat * sin_lat)
    x = (n + alt_m) * cos_lat * math.cos(lon)
    y = (n + alt_m) * cos_lat * math.sin(lon)
    z = (n * (1.0 - WGS84_E2) + alt_m) * sin_lat
    return (x, y, z)


@lru_cache(maxsize=64)
def _station_frame(
    station: GroundStation,
) -> tuple[float, float, float, float, float, float, float]:
    """Fixed ECEF position & sin/cos of latitude and longitude, worked out once per station."""
    lat = math.radians(station.lat_deg)
    lon = math.radians(station.lon_deg)
    return (
        *geodetic_to_ecef(station.lat_deg, station.lon_deg, station.alt_m),
        math.sin(lat),
        math.cos(lat),
        math.sin(lon),
        math.cos(lon),
    )


def look_angles(
    state: State, dt: datetime, station: GroundStation, carrier_hz: float = S_BAND_DOWNLINK_HZ
) -> LookAngles:
    """Compute elevation, azimuth, slant range, range rate & Doppler from a station."""
    gmst = gmst_rad(dt)
    sat_x, sat_y, sat_z = eci_to_ecef(state.x, state.y, state.z, gmst)
    sta_x, sta_y, sta_z, sin_lat, cos_lat, sin_lon, cos_lon = _station_frame(station)

    dx = sat_x - sta_x
    dy = sat_y - sta_y
    dz = sat_z - sta_z

    # Rotate ECEF LOS vector into station local East-North-Up (ENU)
    east = -sin_lon * dx + cos_lon * dy
    north = -sin_lat * cos_lon * dx - sin_lat * sin_lon * dy + cos_lat * dz
    up = cos_lat * cos_lon * dx + cos_lat * sin_lon * dy + sin_lat * dz

    slant_range = math.sqrt(east * east + north * north + up * up)
    el_deg = math.degrees(math.asin(max(-1.0, min(1.0, up / slant_range))))
    az_deg = math.degrees(math.atan2(east, north)) % 360.0

    # Satellite velocity in ECEF: rotate ECI velocity, subtract Earth's rotation
    vx_rot, vy_rot, vz_rot = eci_to_ecef(state.vx, state.vy, state.vz, gmst)
    vx_ecef = vx_rot + OMEGA_EARTH_RAD_S * sat_y
    vy_ecef = vy_rot - OMEGA_EARTH_RAD_S * sat_x
    vz_ecef = vz_rot

    range_rate = (dx * vx_ecef + dy * vy_ecef + dz * vz_ecef) / slant_range
    doppler_hz = -carrier_hz * (range_rate / C_LIGHT_M_S)

    return LookAngles(
        station=station.name,
        elevation_deg=el_deg,
        azimuth_deg=az_deg,
        range_m=slant_range,
        range_rate_m_s=range_rate,
        doppler_hz=doppler_hz,
        in_s_band=el_deg >= station.s_band_mask_deg,
        in_x_band=el_deg >= station.x_band_mask_deg,
    )


def best_contact(
    state: State, dt: datetime, stations: tuple[GroundStation, ...]
) -> LookAngles | None:
    """Return LookAngles for the highest-elevation station currently in S-band contact, or None."""
    best: LookAngles | None = None
    sat_x, sat_y, sat_z = eci_to_ecef(state.x, state.y, state.z, gmst_rad(dt))
    for sta in stations:
        # Below the horizon (most of the time): skip the full look angles
        sta_x, sta_y, sta_z, sin_lat, cos_lat, sin_lon, cos_lon = _station_frame(sta)
        dx, dy, dz = sat_x - sta_x, sat_y - sta_y, sat_z - sta_z
        up = cos_lat * cos_lon * dx + cos_lat * sin_lon * dy + sin_lat * dz
        if up < 0.0 < sta.s_band_mask_deg:
            continue
        la = look_angles(state, dt, sta)
        if la.in_s_band and (best is None or la.elevation_deg > best.elevation_deg):
            best = la
    return best


def _refine_crossing(
    prev_state: State,
    prev_utc: datetime,
    step_s: int,
    station: GroundStation,
    want_in_contact: bool,
) -> tuple[datetime, float]:
    """Step 1 s at a time across a coarse interval to pinpoint AOS or LOS to 1 s."""
    s = prev_state
    best_peak = -90.0
    for dt_s in range(1, step_s + 1):
        s = rk4_step(s, 1.0, accel_fn=gravity_accel)
        t = prev_utc + timedelta(seconds=dt_s)
        la = look_angles(s, t, station)
        if la.in_s_band and la.elevation_deg > best_peak:
            best_peak = la.elevation_deg
        if la.in_s_band == want_in_contact:
            return t, best_peak
    return prev_utc + timedelta(seconds=step_s), best_peak


def _refine_peak(state: State, utc: datetime, seconds: int, station: GroundStation) -> float:
    """Highest elevation over the next `seconds`, checked every second."""
    peak = look_angles(state, utc, station).elevation_deg
    for dt_s in range(1, seconds + 1):
        state = rk4_step(state, 1.0, accel_fn=gravity_accel)
        t = utc + timedelta(seconds=dt_s)
        peak = max(peak, look_angles(state, t, station).elevation_deg)
    return peak


@dataclass(slots=True)
class _ActivePass:
    """A pass being followed, with the sample just before its highest one."""

    aos_utc: datetime
    max_elevation_deg: float
    before_peak: tuple[State, datetime]


def predict_passes(
    state: State,
    start_utc: datetime,
    stations: tuple[GroundStation, ...],
    horizon_s: int = 8 * 3_600,
    step_s: int = 10,
) -> list[PassWindow]:
    """Propagate forward & return upcoming S-band pass windows (AOS, LOS and peak to 1 s).

    Any pass already in progress when horizon_s is reached is propagated to its LOS
    so passes straddling the horizon are never dropped.
    """
    cur_state = state
    cur_utc = start_utc
    active: dict[str, _ActivePass] = {}  # by station name
    passes: list[PassWindow] = []
    max_extension_s = 1_200  # 20 mins max to close any pass straddling horizon_s

    elapsed = 0
    while elapsed <= horizon_s or (active and elapsed <= horizon_s + max_extension_s):
        prev_state = cur_state
        prev_utc = cur_utc
        if elapsed > 0:
            cur_state = rk4_step(cur_state, float(step_s), accel_fn=gravity_accel)
            cur_utc = start_utc + timedelta(seconds=elapsed)

        for sta in stations:
            la = look_angles(cur_state, cur_utc, sta)
            if la.in_s_band:
                if sta.name not in active:
                    if elapsed <= horizon_s:
                        aos, peak = cur_utc, la.elevation_deg
                        if elapsed > 0 and step_s > 1:
                            aos, edge_peak = _refine_crossing(
                                prev_state, prev_utc, step_s, sta, True
                            )
                            peak = max(peak, edge_peak)
                        active[sta.name] = _ActivePass(aos, peak, (prev_state, prev_utc))
                elif la.elevation_deg > active[sta.name].max_elevation_deg:
                    active[sta.name].max_elevation_deg = la.elevation_deg
                    active[sta.name].before_peak = (prev_state, prev_utc)
            elif sta.name in active:
                followed = active.pop(sta.name)
                aos, peak = followed.aos_utc, followed.max_elevation_deg
                if elapsed > 0 and step_s > 1:
                    los, _ = _refine_crossing(prev_state, prev_utc, step_s, sta, False)
                    # The true peak lies within one step either side of the highest sample
                    peak = max(peak, _refine_peak(*followed.before_peak, 2 * step_s, sta))
                else:
                    los = cur_utc
                passes.append(
                    PassWindow(
                        station=sta.name,
                        aos_utc=aos,
                        los_utc=los,
                        max_elevation_deg=peak,
                    )
                )

        elapsed += step_s

    passes.sort(key=lambda p: p.aos_utc)
    return passes
