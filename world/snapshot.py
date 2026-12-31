"""Atomic LIVE exit snapshots and headless catch-up on restart.

World owns `live_state.json` (mission settings, orbital state, power, thermal, contact) and
`fsw` owns `fsw_state_<tick>.bin` (orbit tracker, heaters/overrides, limits, event log,
recorder). Both are saved at the exact same tick via temp-file + fsync + atomic replace, and
older `fsw_state_*.bin` files are deleted only after `live_state.json` is committed so a crash
between the two writes always leaves the previous good pair intact.
"""

import json
import math
import os
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from protocol.generated.packets import ActuatorCmd, Housekeeping
from world.link import FswLink
from world.orbit import State
from world.power import PowerState
from world.sim import MissionConfig, Simulation, start_live_session
from world.stations import best_contact
from world.thermal import ThermalState

DEFAULT_STATE_DIR = Path(".kestrel")
WORLD_STATE_FILE = "live_state.json"
SNAPSHOT_VERSION = 2
MAX_CATCHUP_S = 12 * 3_600  # 12 hours of exact 1 s lockstep catch-up (~3 s wall time)


def fsw_state_filename(tick: int) -> str:
    return f"fsw_state_{tick}.bin"


def _mission_fingerprint(config: MissionConfig) -> dict[str, Any]:
    return {
        "name": config.name,
        "altitude_m": config.altitude_m,
        "inclination_deg": config.inclination_deg,
        "ltan_hours": config.ltan_hours,
        "insertion_epoch_s": config.insertion_epoch.timestamp(),
        "stations": [asdict(s) for s in config.stations],
    }


def _finite_floats(values: list[Any]) -> bool:
    return all(
        isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v) for v in values
    )


def save_live_snapshot(
    sim: Simulation,
    fsw: FswLink,
    state_dir: Path = DEFAULT_STATE_DIR,
) -> bool:
    """Save fsw and world state at the exact same tick using atomic file replacement."""
    state_dir.mkdir(parents=True, exist_ok=True)
    # 1. Ask fsw to atomically write fsw_state_<tick>.bin first (without touching any older save)
    saved_tick = fsw.save_state()
    if saved_tick is None or saved_tick != sim.tick:
        return False

    fsw_file = fsw_state_filename(saved_tick)
    payload: dict[str, Any] = {
        "version": SNAPSHOT_VERSION,
        "mission": _mission_fingerprint(sim.config),
        "tick": sim.tick,
        "utc_s": sim.utc.timestamp(),
        "fsw_state_file": fsw_file,
        "state": sim.state._asdict(),
        "power": asdict(sim.power),
        "thermal": asdict(sim.thermal),
        "last_cmd": asdict(sim.last_cmd) if sim.last_cmd is not None else None,
        "last_hk": asdict(sim.last_hk) if sim.last_hk is not None else None,
        "last_contact_hk": (
            asdict(sim.last_contact_hk) if sim.last_contact_hk is not None else None
        ),
    }

    target = state_dir / WORLD_STATE_FILE
    tmp = state_dir / f"{WORLD_STATE_FILE}.tmp"
    raw = json.dumps(payload, allow_nan=False, separators=(",", ":"))
    try:
        with tmp.open("w", encoding="utf-8") as fh:
            fh.write(raw)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        return False

    # 2. Only after live_state.json is safely replaced, clean up older fsw_state_*.bin files,
    # along with any .tmp left by a save that was cut short
    for old in state_dir.glob("fsw_state_*.bin*"):
        if old.name != fsw_file:
            try:
                old.unlink(missing_ok=True)
            except OSError:
                pass
    return True


def load_live_snapshot(
    config: MissionConfig,
    state_dir: Path = DEFAULT_STATE_DIR,
) -> tuple[Simulation, int, Path] | None:
    """Load and validate world's live_state.json; returns (Simulation, tick, fsw_path) or None."""
    path = state_dir / WORLD_STATE_FILE
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None
        if data.get("version") != SNAPSHOT_VERSION:
            return None
        if data.get("mission") != _mission_fingerprint(config):
            return None

        tick = data["tick"]
        utc_s = data["utc_s"]
        fsw_file = data["fsw_state_file"]
        if not isinstance(tick, int) or isinstance(tick, bool) or tick < 0:
            return None
        if not _finite_floats([utc_s]):
            return None
        if not isinstance(fsw_file, str) or Path(fsw_file).name != fsw_file:
            return None
        utc = datetime.fromtimestamp(float(utc_s), UTC)

        st_d = data["state"]
        state = State(
            float(st_d["x"]),
            float(st_d["y"]),
            float(st_d["z"]),
            float(st_d["vx"]),
            float(st_d["vy"]),
            float(st_d["vz"]),
        )
        if not _finite_floats([state.x, state.y, state.z, state.vx, state.vy, state.vz]):
            return None

        pw_d = data["power"]
        power = PowerState(
            battery_energy_j=float(pw_d["battery_energy_j"]),
            array_power_w=float(pw_d["array_power_w"]),
            load_power_w=float(pw_d["load_power_w"]),
            shunted_power_w=float(pw_d["shunted_power_w"]),
            loss_power_w=float(pw_d["loss_power_w"]),
        )
        if not _finite_floats(
            [
                power.battery_energy_j,
                power.array_power_w,
                power.load_power_w,
                power.shunted_power_w,
                power.loss_power_w,
            ]
        ):
            return None

        th_d = data["thermal"]
        thermal = ThermalState(
            bus_k=float(th_d["bus_k"]),
            battery_k=float(th_d["battery_k"]),
            panel_k=float(th_d["panel_k"]),
            tank_k=float(th_d["tank_k"]),
        )
        if not _finite_floats([thermal.bus_k, thermal.battery_k, thermal.panel_k, thermal.tank_k]):
            return None

        last_cmd_d = data.get("last_cmd")
        last_cmd = ActuatorCmd(**last_cmd_d) if last_cmd_d is not None else None
        last_hk_d = data.get("last_hk")
        last_hk = Housekeeping(**last_hk_d) if last_hk_d is not None else None
        last_contact_d = data.get("last_contact_hk")
        last_contact_hk = Housekeeping(**last_contact_d) if last_contact_d is not None else None
    except OSError, ValueError, TypeError, KeyError, OverflowError:
        return None

    sim = Simulation(config, mode="live", start_utc=utc)
    sim.tick = tick
    sim.utc = utc
    sim.state = state
    sim.power = power
    sim.thermal = thermal
    sim.contact = best_contact(sim.state, sim.utc, config.stations)
    sim.last_cmd = last_cmd
    sim.last_hk = last_hk
    sim.last_contact_hk = last_contact_hk
    return sim, tick, state_dir / fsw_file


def restore_live_session(
    config: MissionConfig,
    target_utc: datetime | None = None,
    state_dir: Path = DEFAULT_STATE_DIR,
    warmup_orbits: int = 5,
) -> tuple[Simulation, FswLink, bool]:
    """Restore a saved LIVE session and catch up to target_utc, or fall back to fresh warm-up.

    Returns (sim, fsw, restored) where restored is True if the previous snapshot was resumed.
    """
    now = target_utc if target_utc is not None else datetime.now(UTC)
    loaded = load_live_snapshot(config, state_dir=state_dir)
    long_gap_s = 0.0

    if loaded is not None:
        sim, saved_tick, fsw_path = loaded
        gap_s = (now - sim.utc).total_seconds()
        if 0.0 <= gap_s <= MAX_CATCHUP_S:
            fsw = FswLink(
                epoch_s=config.insertion_epoch.timestamp(),
                start_orbit=sim.start_orbit,
                state_path=fsw_path,
                state_dir=state_dir,
                away_s=gap_s,
            )
            if fsw.restored_tick == saved_tick:
                try:
                    sim.attach_fsw(fsw, sync=False)
                    if int(gap_s) > 0:
                        sim.step(int(gap_s))
                    return sim, fsw, True
                except BaseException:  # including being asked to stop part-way through
                    fsw.close()
                    raise
            fsw.close()
        elif gap_s > MAX_CATCHUP_S:
            # Record why we restarted fresh after a long break (> 12 hours)
            long_gap_s = gap_s

    sim, fsw = start_live_session(
        config,
        target_utc=now,
        warmup_orbits=warmup_orbits,
        state_dir=state_dir,
        away_s=long_gap_s,
    )
    return sim, fsw, False
