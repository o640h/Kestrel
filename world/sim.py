import math
import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal, NamedTuple

from world.constants import R_EARTH
from world.frames import eci_to_geodetic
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
        self, config: MissionConfig, mode: RunMode = "live", start_utc: datetime | None = None
    ) -> None:
        self.config = config
        self.mode = mode
        a = R_EARTH + config.altitude_m
        self.period_s = orbital_period(a)
        raan_insertion = raan_for_ltan(config.insertion_epoch, config.ltan_hours)

        if mode == "live":
            self.utc = start_utc if start_utc is not None else datetime.now(UTC)
            elapsed = (self.utc - config.insertion_epoch).total_seconds()
            arg_lat_rate = j2_arg_lat_rate(a, config.inclination_deg)
            raan_rate = j2_nodal_precession_rate(a, config.inclination_deg)
            arg_lat = (arg_lat_rate * elapsed) % (2.0 * math.pi)
            raan = (raan_insertion + raan_rate * elapsed) % (2.0 * math.pi)
        else:
            self.utc = start_utc if start_utc is not None else config.insertion_epoch
            arg_lat = 0.0
            raan = raan_for_ltan(self.utc, config.ltan_hours)

        self.state = j2_circular_orbit_state(
            config.altitude_m,
            config.inclination_deg,
            arg_lat_rad=arg_lat,
            raan_rad=raan,
        )

    def step(self, steps: int = 1) -> None:
        """Advance the simulation by 'steps' fixed 1-second RK4 ticks."""
        for _ in range(steps):
            self.state = rk4_step(self.state, 1.0, accel_fn=gravity_accel)
        self.utc += timedelta(seconds=steps)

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
