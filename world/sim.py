import math
import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal, NamedTuple

from world.constants import R_EARTH
from world.frames import eci_to_geodetic
from world.orbit import State, circular_orbit_state, orbital_period, rk4_step
from world.sun import is_in_eclipse, sun_direction_eci

type RunMode = Literal["live", "scenario"]


@dataclass(frozen=True)
class MissionConfig:
    """Parameters loaded from a mission TOML file."""

    name: str
    launch_epoch: datetime
    altitude_m: float
    inclination_deg: float

    @classmethod
    def from_file(cls, path: Path) -> MissionConfig:
        with path.open("rb") as f:
            data = tomllib.load(f)
        epoch = datetime.fromisoformat(data["launch_epoch"]).astimezone(UTC)
        orbit = data["orbit"]
        return cls(
            name=data["name"],
            launch_epoch=epoch,
            altitude_m=float(orbit["altitude_km"]) * 1_000.0,
            inclination_deg=float(orbit["inclination_deg"]),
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


class Simulation:
    """Fixed-step (1 s) orbital simulation supporting LIVE & SCENARIO modes."""

    def __init__(
        self, config: MissionConfig, mode: RunMode = "live", start_utc: datetime | None = None
    ) -> None:
        self.config = config
        self.mode = mode
        self.period_s = orbital_period(R_EARTH + config.altitude_m)

        if mode == "live":
            self.utc = start_utc if start_utc is not None else datetime.now(UTC)
            elapsed = (self.utc - config.launch_epoch).total_seconds()
            mean_motion = (2.0 * math.pi) / self.period_s  # rad/s
            arg_lat = (mean_motion * elapsed) % (2.0 * math.pi)
        else:
            self.utc = start_utc if start_utc is not None else config.launch_epoch
            arg_lat = 0.0

        self.state = circular_orbit_state(
            config.altitude_m,
            config.inclination_deg,
            arg_lat_rad=arg_lat,
        )

    def step(self, steps: int = 1) -> None:
        """Advance the simulation by 'steps' fixed 1-second RK4 ticks."""
        for _ in range(steps):
            self.state = rk4_step(self.state, 1.0)
        self.utc += timedelta(seconds=steps)

    def telemetry(self) -> Telemetry:
        """Compute current telemetry snapshot (lat/lon/alt, eclipse, MET)."""
        lat, lon, alt = eci_to_geodetic(self.state, self.utc)
        sun_dir = sun_direction_eci(self.utc)
        return Telemetry(
            utc=self.utc,
            met_s=(self.utc - self.config.launch_epoch).total_seconds(),
            state=self.state,
            lat_deg=lat,
            lon_deg=lon,
            alt_m=alt,
            period_s=self.period_s,
            in_eclipse=is_in_eclipse(self.state, sun_dir),
        )
