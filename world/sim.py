import math
import tomllib
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal, NamedTuple

from protocol.generated.packets import ActuatorCmd, Event, Housekeeping, SensorTick
from world.constants import R_EARTH
from world.frames import eci_to_geodetic
from world.link import FswLink
from world.orbit import (
    State,
    gravity_accel,
    j2_arg_lat_rate,
    j2_circular_orbit_state,
    j2_nodal_precession_rate,
    orbital_period,
    rk4_step,
)
from world.power import PowerConfig, PowerState, nadir_deck_normal, solar_array_power, step_power
from world.stations import GroundStation, LookAngles, best_contact
from world.sun import is_in_eclipse, mean_sun_ra, sun_direction_eci
from world.thermal import ThermalConfig, ThermalState, step_thermal

type RunMode = Literal["live", "scenario"]


@dataclass(frozen=True)
class MissionConfig:
    """Parameters loaded from a mission TOML file."""

    name: str
    insertion_epoch: datetime
    altitude_m: float
    inclination_deg: float
    ltan_hours: float
    stations: tuple[GroundStation, ...] = ()

    @classmethod
    def from_file(cls, path: Path) -> MissionConfig:
        with path.open("rb") as f:
            data = tomllib.load(f)
        epoch = datetime.fromisoformat(data["insertion_epoch"]).astimezone(UTC)
        orbit = data["orbit"]
        stations = tuple(
            GroundStation(
                name=str(s["name"]),
                lat_deg=float(s["lat_deg"]),
                lon_deg=float(s["lon_deg"]),
                alt_m=float(s.get("alt_m", 0.0)),
                s_band_mask_deg=float(s.get("s_band_mask_deg", 5.0)),
                x_band_mask_deg=float(s.get("x_band_mask_deg", 10.0)),
            )
            for s in data.get("stations", [])
        )
        return cls(
            name=data["name"],
            insertion_epoch=epoch,
            altitude_m=float(orbit["altitude_km"]) * 1_000.0,
            inclination_deg=float(orbit["inclination_deg"]),
            ltan_hours=float(orbit["ltan_hours"]),
            stations=stations,
        )


class Telemetry(NamedTuple):
    """Snapshot of observable state for display or logging."""

    utc: datetime
    met_s: float
    state: State
    lat_deg: float
    lon_deg: float
    alt_m: float
    period_s: float
    in_eclipse: bool


def raan_for_ltan(dt: datetime, ltan_hours: float) -> float:
    """RAAN (rad) that places the ascending node at 'ltan_hours' local solar time."""
    sun_ra = mean_sun_ra(dt)
    offset = math.radians((ltan_hours - 12.0) * 15.0)
    return (sun_ra + offset) % (2.0 * math.pi)


class Simulation:
    """Fixed-step (1 s) orbital simulation supporting LIVE & SCENARIO modes."""

    def __init__(
        self,
        config: MissionConfig,
        mode: RunMode = "live",
        start_utc: datetime | None = None,
        fsw: FswLink | None = None,
    ) -> None:
        self.config = config
        self.mode = mode
        self._fsw = fsw
        self.tick: int = 0
        self.last_hk: Housekeeping | None = None
        self.last_cmd: ActuatorCmd | None = None
        self.last_contact_hk: Housekeeping | None = None
        self.events: deque[Event] = deque(maxlen=64)

        a = R_EARTH + config.altitude_m
        self.period_s = orbital_period(a)
        raan_insertion = raan_for_ltan(config.insertion_epoch, config.ltan_hours)

        if mode == "live":
            self.utc = start_utc if start_utc is not None else datetime.now(UTC)
            elapsed = (self.utc - config.insertion_epoch).total_seconds()
            arg_lat_rate = j2_arg_lat_rate(a, config.inclination_deg)
            raan_rate = j2_nodal_precession_rate(a, config.inclination_deg)
            total_rad = arg_lat_rate * elapsed
            self.start_orbit = max(1, int(total_rad // (2.0 * math.pi)) + 1)
            arg_lat = total_rad % (2.0 * math.pi)
            raan = (raan_insertion + raan_rate * elapsed) % (2.0 * math.pi)
        else:
            self.utc = start_utc if start_utc is not None else config.insertion_epoch
            self.start_orbit = 1
            arg_lat = 0.0
            raan = raan_for_ltan(self.utc, config.ltan_hours)

        self.state = j2_circular_orbit_state(
            config.altitude_m,
            config.inclination_deg,
            arg_lat_rad=arg_lat,
            raan_rad=raan,
        )

        self.power_config = PowerConfig()
        init_sun = sun_direction_eci(self.utc)
        init_eclipsed = is_in_eclipse(self.state, init_sun)
        init_array_w = solar_array_power(
            nadir_deck_normal(self.state),
            init_sun,
            init_eclipsed,
            self.power_config.effective_peak_array_w,
        )
        self.power = PowerState(
            battery_energy_j=0.95 * self.power_config.battery_capacity_j,
            array_power_w=init_array_w,
            load_power_w=self.power_config.bus_load_w,
        )
        self.thermal_config = ThermalConfig()
        self.thermal = ThermalState()
        self.contact: LookAngles | None = best_contact(self.state, self.utc, self.config.stations)

    def sense(self, tick: int) -> SensorTick:
        """Read spacecraft hardware sensors at the current physical state."""
        lat, lon, alt = eci_to_geodetic(self.state, self.utc)
        speed = math.sqrt(
            self.state.vx * self.state.vx
            + self.state.vy * self.state.vy
            + self.state.vz * self.state.vz
        )
        in_eclipse = is_in_eclipse(self.state, sun_direction_eci(self.utc))
        return SensorTick(
            tick=tick,
            utc_s=self.utc.timestamp(),
            x_m=self.state.x,
            y_m=self.state.y,
            z_m=self.state.z,
            vx_m_s=self.state.vx,
            vy_m_s=self.state.vy,
            vz_m_s=self.state.vz,
            lat_deg=lat,
            lon_deg=lon,
            alt_m=alt,
            speed_m_s=speed,
            sun_visible=0 if in_eclipse else 1,
            array_power_w=self.power.array_power_w,
            battery_soc=self.power.soc(self.power_config),
            load_power_w=self.power.load_power_w,
            shunted_power_w=self.power.shunted_power_w,
            bus_temp_c=self.thermal.bus_c,
            battery_temp_c=self.thermal.battery_c,
            panel_temp_c=self.thermal.panel_c,
            tank_temp_c=self.thermal.tank_c,
        )

    def attach_fsw(self, fsw: FswLink, sync: bool = True) -> Housekeeping | None:
        """Attach an FswLink and optionally exchange an initial Housekeeping packet."""
        self._fsw = fsw
        return self.sync_fsw() if sync else self.last_hk

    def sync_fsw(self) -> Housekeeping:
        """Exchange an initial sensor/housekeeping tick with fsw at the current state."""
        if self._fsw is None:
            raise RuntimeError("Simulation has no FswLink attached")
        hk, cmd = self._fsw.step(self.sense(self.tick))
        self.last_hk = hk
        self.last_cmd = cmd
        if self.contact is not None:
            self.last_contact_hk = hk
        self.events.extend(self._fsw.last_events)
        return hk

    def step(self, steps: int = 1) -> None:
        """Advance the simulation by 'steps' fixed 1-second ticks.

        Each tick advances orbital mechanics and electrical power (applying the
        latest heater commands from fsw), then exchanges sensors and replies in
        lockstep when an FswLink is attached.
        """
        for _ in range(steps):
            self.state = rk4_step(self.state, 1.0, accel_fn=gravity_accel)
            self.utc += timedelta(seconds=1)

            sun_dir = sun_direction_eci(self.utc)
            in_eclipse = is_in_eclipse(self.state, sun_dir)
            deck_normal = nadir_deck_normal(self.state)
            array_w = solar_array_power(
                deck_normal,
                sun_dir,
                in_eclipse,
                self.power_config.effective_peak_array_w,
            )
            bat_heater = bool(self.last_cmd.battery_heater_on) if self.last_cmd else False
            tank_heater = bool(self.last_cmd.tank_heater_on) if self.last_cmd else False
            self.contact = best_contact(self.state, self.utc, self.config.stations)
            x_band_on = self.contact is not None and self.contact.in_x_band
            self.power = step_power(
                self.power,
                self.power_config,
                array_w=array_w,
                battery_heater_on=bat_heater,
                tank_heater_on=tank_heater,
                dt=1.0,
                x_band_tx_on=x_band_on,
            )
            alt_m = (
                math.sqrt(
                    self.state.x * self.state.x
                    + self.state.y * self.state.y
                    + self.state.z * self.state.z
                )
                - R_EARTH
            )
            # X-band TX radiates x_band_rf_w; remainder dissipates as bus heat
            bus_heat_w = self.power_config.bus_load_w + (
                max(0.0, self.power_config.x_band_load_w - self.power_config.x_band_rf_w)
                if x_band_on
                else 0.0
            )
            self.thermal = step_thermal(
                self.thermal,
                self.thermal_config,
                deck_normal=deck_normal,
                sun_dir=sun_dir,
                in_eclipse=in_eclipse,
                array_power_w=array_w,
                bus_load_w=bus_heat_w,
                battery_heater_w=self.power_config.battery_heater_w if bat_heater else 0.0,
                tank_heater_w=self.power_config.tank_heater_w if tank_heater else 0.0,
                dt=1.0,
                altitude_m=alt_m,
                shunted_power_w=self.power.shunted_power_w,
                battery_loss_w=self.power.loss_power_w,
            )

            self.tick += 1
            if self._fsw is not None:
                hk, cmd = self._fsw.step(self.sense(self.tick))
                self.last_hk = hk
                self.last_cmd = cmd
                if self.contact is not None:
                    self.last_contact_hk = hk
                self.events.extend(self._fsw.last_events)

    def telemetry(self) -> Telemetry:
        """Compute current telemetry snapshot (lat/lon/alt, eclipse, MET)."""
        lat, lon, alt = eci_to_geodetic(self.state, self.utc)
        sun_dir = sun_direction_eci(self.utc)
        return Telemetry(
            utc=self.utc,
            met_s=(self.utc - self.config.insertion_epoch).total_seconds(),
            state=self.state,
            lat_deg=lat,
            lon_deg=lon,
            alt_m=alt,
            period_s=self.period_s,
            in_eclipse=is_in_eclipse(self.state, sun_dir),
        )


def start_live_session(
    config: MissionConfig,
    target_utc: datetime | None = None,
    warmup_orbits: int = 5,
    state_dir: Path | None = None,
    away_s: float = 0.0,
) -> tuple[Simulation, FswLink]:
    """Start a LIVE Simulation + Rust fsw pair warmed up headless to target_utc.

    Starts 'warmup_orbits' orbits before target_utc and steps in lockstep with fsw
    so battery, temperatures, heaters, period and recent events are already mid-cycle.
    """
    now = target_utc if target_utc is not None else datetime.now(UTC)
    a = R_EARTH + config.altitude_m
    nodal_period_s = (2.0 * math.pi) / j2_arg_lat_rate(a, config.inclination_deg)
    elapsed_since_launch = max(0, int((now - config.insertion_epoch).total_seconds()))
    warmup_s = min(round(warmup_orbits * nodal_period_s), elapsed_since_launch)

    start_utc = now - timedelta(seconds=warmup_s)
    sim = Simulation(config, mode="live", start_utc=start_utc)
    fsw = FswLink(
        epoch_s=config.insertion_epoch.timestamp(),
        start_orbit=sim.start_orbit,
        state_dir=state_dir,
        away_s=away_s,
    )
    try:
        sim.attach_fsw(fsw)
        if warmup_s > 0:
            sim.step(warmup_s)
    except Exception:
        fsw.close()
        raise
    return sim, fsw
