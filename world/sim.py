import math
import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal, NamedTuple

from protocol.generated.packets import ActuatorCmd, Housekeeping, SensorTick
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
from world.sun import is_in_eclipse, mean_sun_ra, sun_direction_eci

type RunMode = Literal["live", "scenario"]


@dataclass(frozen=True)
class MissionConfig:
    """Parameters loaded from a mission TOML file."""

    name: str
    insertion_epoch: datetime
    altitude_m: float
    inclination_deg: float
    ltan_hours: float

    @classmethod
    def from_file(cls, path: Path) -> MissionConfig:
        with path.open("rb") as f:
            data = tomllib.load(f)
        epoch = datetime.fromisoformat(data["insertion_epoch"]).astimezone(UTC)
        orbit = data["orbit"]
        return cls(
            name=data["name"],
            insertion_epoch=epoch,
            altitude_m=float(orbit["altitude_km"]) * 1_000.0,
            inclination_deg=float(orbit["inclination_deg"]),
            ltan_hours=float(orbit["ltan_hours"]),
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

    def sense(self, tick: int) -> SensorTick:
        """Read spacecraft hardware sensors at the current physical state."""
        lat, lon, alt = eci_to_geodetic(self.state, self.utc)
        speed = math.sqrt(
            self.state.vx * self.state.vx
            + self.state.vy * self.state.vy
            + self.state.vz * self.state.vz
        )
        in_eclipse = is_in_eclipse(self.state, sun_direction_eci(self.utc))
        # Placeholder power & thermal readings until world/power.py and world/thermal.py land
        return SensorTick(
            tick=tick,
            utc_s=self.utc.timestamp(),
            lat_deg=lat,
            lon_deg=lon,
            alt_m=alt,
            speed_m_s=speed,
            sun_visible=0 if in_eclipse else 1,
            array_power_w=0.0 if in_eclipse else 300.0,
            battery_soc=0.80,
            load_power_w=100.0,
            bus_temp_c=18.0,
            battery_temp_c=10.0,
            panel_temp_c=20.0,
            tank_temp_c=12.0,
        )

    def attach_fsw(self, fsw: FswLink) -> Housekeeping:
        """Attach an FswLink and exchange the initial tick 0 Housekeeping packet."""
        self._fsw = fsw
        return self.sync_fsw()

    def sync_fsw(self) -> Housekeeping:
        """Exchange an initial sensor/housekeeping tick with fsw at the current state."""
        if self._fsw is None:
            raise RuntimeError("Simulation has no FswLink attached")
        hk, cmd = self._fsw.step(self.sense(self.tick))
        self.last_hk = hk
        self.last_cmd = cmd
        return hk

    def step(self, steps: int = 1) -> None:
        """Advance the simulation by 'steps' fixed 1-second RK4 ticks.

        When an FswLink is attached, each tick steps physics by 1 s, reads sensors
        at the new state, and exchanges packets with fsw in lockstep (storing
        last_cmd for heaters once power & thermal arrive).
        """
        for _ in range(steps):
            self.state = rk4_step(self.state, 1.0, accel_fn=gravity_accel)
            self.utc += timedelta(seconds=1)
            self.tick += 1
            if self._fsw is not None:
                hk, cmd = self._fsw.step(self.sense(self.tick))
                self.last_hk = hk
                self.last_cmd = cmd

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
