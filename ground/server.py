"""Web console bridge: GroundLink (CCSDS over UDP) on one side, browser WebSockets on the other.

All physics the console shows is computed here with the hand-written `world` modules, so the
browser only ever draws numbers it was given.
"""

import argparse
import asyncio
import json
import math
import sys
import time
from collections import deque
from collections.abc import AsyncIterator, Callable, Coroutine, Iterable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from aiohttp import WSCloseCode, WSMsgType, web

from ground.link import GroundLink, RunMode
from protocol.generated import packets as p
from protocol.generated.packets import Event, Housekeeping
from world.constants import MU_EARTH, R_EARTH
from world.frames import eci_to_ecef, eci_to_geodetic, gmst_rad
from world.orbit import (
    State,
    gravity_accel,
    orbit_raan,
    orbital_period,
    rk4_step,
    specific_energy,
)
from world.power import PowerConfig
from world.sim import MissionConfig
from world.stations import GroundStation, PassWindow, look_angles, predict_passes
from world.sun import is_in_eclipse, sun_direction_eci

POLL_HZ = 20.0
PUSH_HZ = 4.0
WARPS = (1, 10, 100, 1000)

_PASS_HORIZON_S = 8 * 3_600
_PASS_REFRESH_WALL_S = 30.0
_PASS_REFRESH_MISSION_S = 600.0  # at 1000x, 30 s of wall time is a whole 8 h horizon
_MAX_PREDICT_S = 24 * 3_600  # beyond this the last-known state is too old to propagate
_ACK_TIMEOUT_S = 5.0
_PROPAGATE_STEP_S = 10.0
_TRAIL_POINTS = 240
_CAMERA_MAX_LAT = math.radians(45.0)
_CAMERA_LEAN = 0.2  # how far the globe camera leans towards the craft itself
_GLOBE_CLOCK_GAIN = 0.1  # share of the clock error taken up on each poll
_CHART_ORBITS = 3
_MAX_UTC_S = 4_102_444_800.0  # year 2100
_SEND_TIMEOUT_S = 2.0
_WEB_DIST = Path(__file__).parent / "web" / "dist"

_RATED = PowerConfig()

COMMANDS = {
    "PING": p.CMD_PING,
    "TIME_SYNC": p.CMD_TIME_SYNC,
    "DUMP_STORED": p.CMD_DUMP_STORED,
    "SET_HEATER": p.CMD_SET_HEATER,
    "CLEAR_RECORDER": p.CMD_CLEAR_RECORDER,
}
_CMD_NAMES = {cmd_id: name for name, cmd_id in COMMANDS.items()}
_HEATER_TARGETS = {
    "battery": p.HEATER_TARGET_BATTERY,
    "tank": p.HEATER_TARGET_TANK,
}
_HEATER_MODES = {
    "auto": p.HEATER_MODE_AUTO,
    "on": p.HEATER_MODE_ON,
    "off": p.HEATER_MODE_OFF,
}
_MAX_HEATER_OVERRIDE_S = 86_400.0
_SEVERITY = {p.SEV_INFO: "info", p.SEV_YELLOW: "yellow", p.SEV_RED: "red"}

_LIMIT_NAMES = {
    p.LIMIT_BAT_SOC_RED: "battery charge",
    p.LIMIT_BAT_SOC_YELLOW: "battery charge",
    p.LIMIT_BAT_TEMP_RED: "battery temperature",
    p.LIMIT_BAT_TEMP_YELLOW: "battery temperature",
    p.LIMIT_BUS_TEMP_RED: "bus temperature",
    p.LIMIT_BUS_TEMP_YELLOW: "bus temperature",
    p.LIMIT_TANK_TEMP_RED: "tank temperature",
    p.LIMIT_TANK_TEMP_YELLOW: "tank temperature",
}
_CHARGE_LIMITS = p.LIMIT_BAT_SOC_RED | p.LIMIT_BAT_SOC_YELLOW
_RED_LIMITS = (
    p.LIMIT_BAT_SOC_RED | p.LIMIT_BAT_TEMP_RED | p.LIMIT_BUS_TEMP_RED | p.LIMIT_TANK_TEMP_RED
)

# Mirrors fsw/src/limits.cpp, which owns the thresholds (tests/test_server.py checks they agree).
# Rows: key, housekeeping field, yellow bit, red bit, (red low, yellow low, yellow high, red high)
_LIMITS: tuple[tuple[str, str, int, int, tuple[float | None, ...]], ...] = (
    (
        "battery_soc",
        "battery_soc",
        p.LIMIT_BAT_SOC_YELLOW,
        p.LIMIT_BAT_SOC_RED,
        (0.15, 0.30, None, None),
    ),
    ("bus", "bus_temp_c", p.LIMIT_BUS_TEMP_YELLOW, p.LIMIT_BUS_TEMP_RED, (-10.0, 0.0, 40.0, 50.0)),
    (
        "battery",
        "battery_temp_c",
        p.LIMIT_BAT_TEMP_YELLOW,
        p.LIMIT_BAT_TEMP_RED,
        (0.0, 3.0, 40.0, 45.0),
    ),
    ("panel", "panel_temp_c", 0, 0, (None, None, None, None)),  # fsw does not monitor the panels
    (
        "tank",
        "tank_temp_c",
        p.LIMIT_TANK_TEMP_YELLOW,
        p.LIMIT_TANK_TEMP_RED,
        (-10.0, -7.0, 45.0, 50.0),
    ),
)

_HISTORY_FIELDS: tuple[tuple[str, int], ...] = (
    ("tick", 0),
    ("utc_s", 0),
    ("battery_soc", 4),
    ("array_power_w", 1),
    ("load_power_w", 1),
    ("shunted_power_w", 1),
    ("bus_temp_c", 2),
    ("battery_temp_c", 2),
    ("panel_temp_c", 2),
    ("tank_temp_c", 2),
    ("alt_m", 0),
    ("in_eclipse", 0),
)


@dataclass(slots=True)
class ConsoleEntry:
    """One operator command and what came back."""

    id: int
    utc_s: float
    text: str
    state: str  # pending | ok | rejected | no_contact | timeout | error
    response: str = ""
    sent_mono: float = 0.0
    seq_id: int | None = None
    is_dump: bool = False


def _finite(value: float) -> float | None:
    """JSON has no NaN or infinity; a broken reading becomes null and shows as a dash."""
    return value if math.isfinite(value) else None


def format_event(ev: Event) -> str:
    """Human-readable text for one flight software event."""
    match ev.event_id:
        case p.EVENT_ECLIPSE_ENTER:
            return "Eclipse entry"
        case p.EVENT_ECLIPSE_EXIT:
            return "Eclipse exit"
        case p.EVENT_BAT_HEATER_ON:
            return "Battery heater on"
        case p.EVENT_BAT_HEATER_OFF:
            return "Battery heater off"
        case p.EVENT_TANK_HEATER_ON:
            return "Tank heater on"
        case p.EVENT_TANK_HEATER_OFF:
            return "Tank heater off"
        case p.EVENT_LIMIT_YELLOW | p.EVENT_LIMIT_RED | p.EVENT_LIMIT_CLEARED:
            name = _LIMIT_NAMES.get(ev.limit, f"0x{ev.limit:04x}")
            if not math.isfinite(ev.value):
                reading = "no reading"
            elif ev.limit & _CHARGE_LIMITS:
                reading = f"{ev.value * 100.0:.1f} %"
            else:
                reading = f"{ev.value:.1f} °C"
            colour = "Red" if ev.limit & _RED_LIMITS else "Yellow"
            cleared = " cleared" if ev.event_id == p.EVENT_LIMIT_CLEARED else ""
            return f"{colour} limit{cleared}: {name} {reading}"
        case p.EVENT_FSW_STARTED:
            return "Software started"
        case p.EVENT_FSW_RESTORED:
            return "Software restored"
        case p.EVENT_CMD_RECEIVED:
            cmd_id = round(ev.value) if math.isfinite(ev.value) else -1
            name = _CMD_NAMES.get(cmd_id, f"cmd {cmd_id}")
            return f"{name} accepted"
        case p.EVENT_CMD_REJECTED:
            cmd_id = round(ev.value) if math.isfinite(ev.value) else -1
            name = _CMD_NAMES.get(cmd_id, f"cmd {cmd_id}")
            return f"{name} rejected"
        case p.EVENT_S_BAND_ON:
            return "S-band on"
        case p.EVENT_S_BAND_OFF:
            return "S-band off"
        case p.EVENT_X_BAND_ON:
            return "X-band on"
        case p.EVENT_X_BAND_OFF:
            return "X-band off"
    return f"Event {ev.event_id} ({ev.value:.2f})"


def net_power_w(hk: Housekeeping) -> float:
    """Power into (+) or out of (-) the battery."""
    return hk.array_power_w - hk.load_power_w - hk.shunted_power_w


def history_columns(history: list[Housekeeping]) -> dict[str, list[float | None]]:
    """History as one array per field: a third of the size of a list of objects at 4 Hz."""
    columns = {
        name: [_finite(round(getattr(hk, name), digits)) for hk in history]
        for name, digits in _HISTORY_FIELDS
    }
    columns["net_power_w"] = [_finite(round(net_power_w(hk), 1)) for hk in history]
    columns["recorder_fill"] = [
        _finite(round(hk.recorder_frames / p.RECORDER_CAP, 4)) for hk in history
    ]
    return columns


def limit_rows(hk: Housekeeping | None) -> list[dict[str, Any]]:
    """Onboard limits with the state fsw itself reports in limit_flags."""
    flags = hk.limit_flags if hk is not None else 0
    rows = []
    for key, field, yellow_bit, red_bit, (red_lo, yel_lo, yel_hi, red_hi) in _LIMITS:
        rows.append(
            {
                "key": key,
                "value": _finite(getattr(hk, field)) if hk is not None else None,
                "red_low": red_lo,
                "yellow_low": yel_lo,
                "yellow_high": yel_hi,
                "red_high": red_hi,
                "state": "red" if flags & red_bit else "yellow" if flags & yellow_bit else "ok",
            }
        )
    return rows


def _hk_state(hk: Housekeeping) -> State:
    return State(hk.x_m, hk.y_m, hk.z_m, hk.vx_m_s, hk.vy_m_s, hk.vz_m_s)


def _believable(hk: Housekeeping) -> bool:
    """Whether a frame's time and position can be flown on from: finite, and in orbit at all."""
    s = _hk_state(hk)
    if not all(math.isfinite(v) for v in (hk.utc_s, s.x, s.y, s.z, s.vx, s.vy, s.vz)):
        return False
    radius_m = math.hypot(s.x, s.y, s.z)
    speed_m_s = math.hypot(s.vx, s.vy, s.vz)
    return (
        0.0 < hk.utc_s < _MAX_UTC_S
        and R_EARTH < radius_m < 10.0 * R_EARTH
        and 100.0 < speed_m_s < 12_000.0
    )


def _records(count: int) -> str:
    return f"{count:,} Record" + ("" if count == 1 else "s")


def _utc(utc_s: float) -> datetime:
    return datetime.fromtimestamp(utc_s, UTC)


def _period_s(fix: Housekeeping) -> float:
    """Orbital period as reported, or worked out from the position if that reading is broken."""
    if 3_600.0 < fix.period_s < 172_800.0:
        return fix.period_s
    return orbital_period(-MU_EARTH / (2.0 * specific_energy(_hk_state(fix))))


def propagate(state: State, duration_s: float) -> State:
    """Coast a state forward or backward under gravity alone."""
    step = math.copysign(_PROPAGATE_STEP_S, duration_s)
    whole = int(abs(duration_s) / _PROPAGATE_STEP_S)
    for _ in range(whole):
        state = rk4_step(state, step, accel_fn=gravity_accel)
    rest = duration_s - whole * step
    return rk4_step(state, rest, accel_fn=gravity_accel) if rest else state


def orbit_readout(s: State, utc_s: float) -> dict[str, Any]:
    """Where the craft is, which way its orbit faces, and whether the Sun can see it."""
    dt = _utc(utc_s)
    hx = s.y * s.vz - s.z * s.vy
    hy = s.z * s.vx - s.x * s.vz
    hz = s.x * s.vy - s.y * s.vx
    h = math.sqrt(hx * hx + hy * hy + hz * hz)
    lat_deg, lon_deg, alt_m = eci_to_geodetic(s, dt)
    sun = sun_direction_eci(dt)
    sin_beta = (hx * sun[0] + hy * sun[1] + hz * sun[2]) / h
    return {
        "utc_s": utc_s,
        "position_m": (s.x, s.y, s.z),
        "velocity_m_s": (s.vx, s.vy, s.vz),
        "sun_eci": sun,
        "alt_m": alt_m,
        "speed_m_s": math.sqrt(s.vx * s.vx + s.vy * s.vy + s.vz * s.vz),
        "lat_deg": lat_deg,
        "lon_deg": lon_deg,
        "inclination_deg": math.degrees(math.acos(max(-1.0, min(1.0, hz / h)))),
        "raan_deg": math.degrees(orbit_raan(s)),
        "beta_deg": math.degrees(math.asin(max(-1.0, min(1.0, sin_beta)))),
        "in_eclipse": is_in_eclipse(s, sun),
    }


def load_split(hk: Housekeeping, rated: PowerConfig = _RATED) -> dict[str, float | None]:
    """Share the measured load between its users, always adding up to the measured total.

    Telemetry carries one total plus which heaters are on, so each heater gets its rated draw. What
    is left above the avionics' own load can only be the X-band transmitter.
    """
    total = _finite(hk.load_power_w)
    if total is None:
        return dict.fromkeys(("avionics_w", "transmitter_w", "battery_heater_w", "tank_heater_w"))
    # The load is measured before a heater answers its switch, so never take more than is there
    spare = max(0.0, total - rated.bus_load_w)
    battery = min(spare, rated.battery_heater_w if hk.battery_heater_on else 0.0)
    tank = min(spare - battery, rated.tank_heater_w if hk.tank_heater_on else 0.0)
    rest = spare - battery - tank
    # Likewise a heater just switched off still shows for a second: too little to be the transmitter
    transmitter = rest if rest > 0.9 * rated.x_band_load_w else 0.0
    return {
        "avionics_w": total - battery - tank - transmitter,
        "transmitter_w": transmitter,
        "battery_heater_w": battery,
        "tank_heater_w": tank,
    }


def camera_direction(s: State, gmst: float) -> tuple[float, float, float]:
    """Earth-fixed direction to look at the globe from, turning steadily with the orbit.

    Sitting right above the craft would whip the view round at each pole, where longitude changes
    by almost 180 degrees in minutes. Following the angle flown since the ascending node instead
    keeps the turn even, with the craft always on the near side.
    """
    hx, hy, hz = s.y * s.vz - s.z * s.vy, s.z * s.vx - s.x * s.vz, s.x * s.vy - s.y * s.vx
    h = math.sqrt(hx * hx + hy * hy + hz * hz)
    tilt = math.hypot(hx, hy)  # zero for an equatorial orbit, which has no node
    nx, ny = (-hy / tilt, hx / tilt) if tilt > 1e-9 * h else (1.0, 0.0)
    # h x n: the direction flown when crossing the node
    mx, my, mz = -hz * ny / h, hz * nx / h, (hx * ny - hy * nx) / h
    u = math.atan2(s.x * mx + s.y * my + s.z * mz, s.x * nx + s.y * ny)
    swing = u - _CAMERA_LEAN * math.sin(2.0 * u)
    lon = math.atan2(ny, nx) - gmst + (swing if hz >= 0.0 else -swing)
    lat = _CAMERA_MAX_LAT * math.sin(u) * tilt / h
    return (math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat))


class ConsoleBridge:
    """Turns a GroundLink into JSON snapshots and browser messages into link calls."""

    def __init__(
        self,
        link: GroundLink,
        mission: MissionConfig,
        now_mono: Callable[[], float] = time.monotonic,
        now_utc_s: Callable[[], float] = time.time,
    ) -> None:
        self.link = link
        self.mission = mission
        self.error: str | None = None
        self.console: deque[ConsoleEntry] = deque(maxlen=100)
        self._now_mono = now_mono
        self._now_utc_s = now_utc_s
        self._next_entry_id = 1
        # Estimated spacecraft time, kept running between frames
        self._clock_utc_s: float | None = None
        self._clock_mono = now_mono()
        self._clock_hk: Housekeeping | None = None
        # Newest frame whose time and position make sense: everything below flies on from it
        self._fix: Housekeeping | None = None
        # Last received state coasted to the estimated time (for the orbit, passes and globe)
        self._coast_state: State | None = None
        self._coast_utc_s = 0.0
        self._globe_utc_s: float | None = None
        self._history: dict[str, list[float | None]] = {}
        self._history_key: tuple[float, ...] | None = None
        self.history_rev = 0
        self._passes: list[PassWindow] = []
        self._passes_mono = -math.inf
        self._passes_utc_s = -math.inf
        self._passes_contact: str | None = None

    # -- polling ---------------------------------------------------------------------------------

    def poll(self) -> None:
        """Drain the link, then advance clocks and match acks to console entries."""
        if self.error is not None:
            return
        try:
            self.link.poll()
        except RuntimeError as exc:
            self.error = str(exc)
            print(f"ground: {self.error}", file=sys.stderr)
        self._advance_clock()
        self._resolve_commands()

    def _advance_clock(self) -> None:
        now = self._now_mono()
        elapsed = now - self._clock_mono
        self._clock_mono = now
        newest = self.link.last_hk
        if newest is None:
            self._fix = None
        elif newest is not self._fix and _believable(newest):
            self._fix = newest
        hk = self._fix
        if hk is None:
            self._clock_utc_s = None
            self._clock_hk = None
            self._coast_state = None
            self._globe_utc_s = None
            self._passes = []
            self._passes_mono = -math.inf
            return
        if hk is not self._clock_hk:
            self._clock_hk = hk
            self._clock_utc_s = hk.utc_s
            self._coast_state = _hk_state(hk)
            self._coast_utc_s = hk.utc_s
        elif self._clock_utc_s is not None and self.link.mode == "scenario" and self.error is None:
            self._clock_utc_s += elapsed * self.link.warp
        if self.link.mode == "live":
            self._clock_utc_s = max(hk.utc_s, self._now_utc_s())

        assert self._clock_utc_s is not None and self._coast_state is not None
        target = min(self._clock_utc_s, hk.utc_s + _MAX_PREDICT_S)
        if target > self._coast_utc_s:
            self._coast_state = propagate(self._coast_state, target - self._coast_utc_s)
            self._coast_utc_s = target
        self._advance_globe_clock(elapsed)

    def _advance_globe_clock(self, elapsed: float) -> None:
        """Run the globe at an even pace.

        Frames arrive with jitter, which at 100x is several seconds of flight. The globe's clock
        runs steadily at the warp rate and eases towards the true one, so motion stays smooth.
        """
        rate = self.link.warp if self.link.mode == "scenario" else 1
        if self._globe_utc_s is not None:
            self._globe_utc_s += elapsed * rate
            error = self._coast_utc_s - self._globe_utc_s
            if abs(error) <= 2.0 * rate:
                self._globe_utc_s += error * _GLOBE_CLOCK_GAIN
                return
        self._globe_utc_s = self._coast_utc_s

    def _resolve_commands(self) -> None:
        pending = [e for e in self.console if e.state == "pending"]
        while self.link.acks:
            ack = self.link.acks.popleft()
            for entry in pending:
                if entry.seq_id == ack.seq_id and not entry.is_dump:
                    if ack.status == p.ACK_OK:
                        entry.state = "ok"
                        if ack.cmd_id == p.CMD_TIME_SYNC:
                            entry.response = f"{ack.value:+,.0f} ms"
                        elif ack.cmd_id == p.CMD_SET_HEATER:
                            entry.response = (
                                "Auto" if ack.value == 0.0 else f"Override {ack.value:,.0f} s"
                            )
                        elif ack.cmd_id == p.CMD_CLEAR_RECORDER:
                            entry.response = f"{round(ack.value):,} Cleared"
                        else:
                            entry.response = ""
                    else:
                        entry.state = "rejected"
                        entry.response = (
                            "Unknown Command"
                            if ack.status == p.ACK_UNKNOWN
                            else "Rejected By Flight Software"
                        )
        now = self._now_mono()
        for entry in pending:
            if entry.state != "pending":
                continue
            if self.link.contact_station is None:
                entry.state = "timeout"
                entry.response = "Contact Lost"
            elif entry.is_dump:
                if self.link.dumping:
                    entry.response = _records(self.link.dump_records)
                else:
                    entry.state = "ok"
                    entry.response = _records(self.link.dump_records)
            elif now - entry.sent_mono >= _ACK_TIMEOUT_S:
                entry.state = "timeout"
                entry.response = "No Reply"

    # -- browser messages ------------------------------------------------------------------------

    def handle_message(self, raw: str) -> None:
        """Apply one JSON message from the browser; anything malformed is reported, never raised."""
        try:
            msg = json.loads(raw)
        except ValueError:
            msg = None
        match msg:
            case {"type": "command", "cmd": str(cmd)}:
                self._command(cmd.strip().upper(), msg.get("arg_f64"), msg.get("args"))
            case {"type": "ctrl", "mode": "live" | "scenario" as mode}:
                self._set_mode(mode)
            case {"type": "ctrl", "warp": int(warp)} if warp in WARPS and warp is not True:
                if self.link.mode == "scenario":
                    self.link.set_warp(warp)
            case _:
                self._log("?", "error", "Malformed Message")

    def _log(self, text: str, state: str, response: str = "") -> ConsoleEntry:
        utc_s = self._clock_utc_s if self._clock_utc_s is not None else self._now_utc_s()
        entry = ConsoleEntry(self._next_entry_id, utc_s, text[:64], state, response)
        entry.sent_mono = self._now_mono()
        self._next_entry_id += 1
        self.console.append(entry)
        return entry

    def _unreachable(self, text: str) -> bool:
        """Whether nothing can be sent now, logging the command with the reason if so."""
        if self.error is not None:
            self._log(text, "error", "World Stopped")
        elif self.link.contact_station is None:
            self._log(text, "no_contact", "No Contact")
        else:
            return False
        return True

    def _command(self, cmd: str, arg: object, args: object = None) -> None:
        if cmd not in COMMANDS:
            self._log(cmd, "error", "Unknown Command")
            return

        if args is not None:
            if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
                self._log(cmd, "error", "Invalid Argument")
                return
            raw_args: list[str] = args
        else:
            raw_args = []

        if cmd == "SET_HEATER":
            self._command_set_heater(raw_args)
            return

        if cmd == "CLEAR_RECORDER":
            if raw_args or arg is not None:
                self._log(cmd, "error", "Invalid Argument")
                return
            if self._unreachable(cmd):
                return
            if self.link.dumping:
                self._log(cmd, "error", "Already Running")
                return
            seq_id = self.link.send_command(p.CMD_CLEAR_RECORDER)
            self._log(cmd, "pending").seq_id = seq_id
            return

        value: float | None = None
        if raw_args:
            if len(raw_args) > 1:
                self._log(cmd, "error", "Invalid Argument")
                return
            try:
                parsed = float(raw_args[0])
            except ValueError:
                self._log(cmd, "error", "Invalid Number")
                return
            if not abs(parsed) < 1e15:
                self._log(cmd, "error", "Invalid Number")
                return
            value = parsed
        elif arg is not None:
            # Written this way round so that NaN is refused too
            if not isinstance(arg, int | float) or isinstance(arg, bool) or not abs(arg) < 1e15:
                self._log(cmd, "error", "Invalid Number")
                return
            value = float(arg)
        text = cmd if value is None else f"{cmd} {value:.15g}"
        if self._unreachable(text):
            return

        if cmd == "DUMP_STORED":
            # Page through GroundLink's transfer: one bare command returns at most 64 frames
            if self.link.start_dump(value or 0.0):
                self._log(text, "pending").is_dump = True
            else:
                self._log(text, "error", "Already Running")
            return
        if cmd == "TIME_SYNC" and value is None:
            value = self._clock_utc_s if self._clock_utc_s is not None else self._now_utc_s()
        seq_id = self.link.send_command(COMMANDS[cmd], arg_f64=value or 0.0)
        self._log(text, "pending").seq_id = seq_id

    def _command_set_heater(self, args: list[str]) -> None:
        text = " ".join(["SET_HEATER", *args])
        if len(args) not in (2, 3):
            self._log(text, "error", "See HELP")
            return
        target_name, mode_name = args[0].lower(), args[1].lower()
        target = _HEATER_TARGETS.get(target_name)
        mode = _HEATER_MODES.get(mode_name)
        if target is None or mode is None:
            self._log(text, "error", "See HELP")
            return
        duration_s = 0.0
        if len(args) == 3:
            if mode == p.HEATER_MODE_AUTO:
                self._log(text, "error", "Invalid Duration")
                return
            try:
                duration_s = float(args[2])
            except ValueError:
                self._log(text, "error", "Invalid Duration")
                return
            if not (1.0 <= duration_s <= _MAX_HEATER_OVERRIDE_S):
                self._log(text, "error", "Invalid Duration")
                return
        if self._unreachable(text):
            return
        arg_u64 = (target << 8) | mode
        seq_id = self.link.send_command(p.CMD_SET_HEATER, arg_u64=arg_u64, arg_f64=duration_s)
        self._log(text, "pending").seq_id = seq_id

    def _set_mode(self, mode: RunMode) -> None:
        if self.error is None and mode != self.link.mode:
            self.link.set_mode(mode)
            self._advance_clock()

    # -- snapshot --------------------------------------------------------------------------------

    def _refresh_passes(self, now_utc_s: float) -> None:
        now = self._now_mono()
        contact = self.link.contact_station
        if (
            now - self._passes_mono < _PASS_REFRESH_WALL_S
            and abs(now_utc_s - self._passes_utc_s) < _PASS_REFRESH_MISSION_S
            and contact == self._passes_contact
        ):
            return
        if self._coast_state is None:
            return
        previous = self._passes
        self._passes = predict_passes(
            self._coast_state, _utc(self._coast_utc_s), self.mission.stations, _PASS_HORIZON_S
        )
        # A pass already under way is predicted from now on: keep its real rise and peak
        for i, new in enumerate(self._passes):
            for old in previous:
                if old.station == new.station and old.aos_utc < new.aos_utc <= old.los_utc:
                    self._passes[i] = PassWindow(
                        new.station,
                        old.aos_utc,
                        new.los_utc,
                        max(old.max_elevation_deg, new.max_elevation_deg),
                    )
        self._passes_mono = now
        self._passes_utc_s = now_utc_s
        self._passes_contact = contact

    def _pass_rows(self, now_utc_s: float) -> list[dict[str, Any]]:
        rows = []
        for w in self._passes:
            aos, los = w.aos_utc.timestamp(), w.los_utc.timestamp()
            if los <= now_utc_s:
                continue
            active = aos <= now_utc_s
            rows.append(
                {
                    "station": w.station,
                    "aos_utc_s": aos,
                    "los_utc_s": los,
                    "duration_s": w.duration_s,
                    "max_elevation_deg": w.max_elevation_deg,
                    "active": active,
                    "label": "Now" if active else None,
                    "countdown_s": (los if active else aos) - now_utc_s,
                }
            )
        return rows

    def _radio(self, fix: Housekeeping) -> dict[str, Any] | None:
        station = next(
            (s for s in self.mission.stations if s.name == self.link.contact_station), None
        )
        if station is None:
            return None
        la = look_angles(_hk_state(fix), _utc(fix.utc_s), station)
        return {
            "station": la.station,
            "elevation_deg": la.elevation_deg,
            "azimuth_deg": la.azimuth_deg,
            "range_m": la.range_m,
            "doppler_hz": la.doppler_hz,
            "in_x_band": la.in_x_band,
        }

    def _orbit(self) -> dict[str, Any] | None:
        """The orbit now: the last downlinked state, coasted under gravity until the next arrives.

        Built only from what the ground has received, so it drifts from the truth as far as the
        ground's force model is wrong, and each pass corrects it.
        """
        hk = self._fix
        if hk is None or self._coast_state is None or self._clock_utc_s is None:
            return None
        if self.link.contact_station is not None:
            source = "telemetry"
        else:
            # Prediction gives up after a day, and the numbers stop there
            source = "predicted" if self._clock_utc_s <= hk.utc_s + _MAX_PREDICT_S else "stale"
        return {"source": source, **orbit_readout(self._coast_state, self._coast_utc_s)}

    def _globe(self) -> dict[str, Any] | None:
        """Earth-fixed scene in Earth radii: craft, the orbit it has just flown, and the Sun."""
        if self._coast_state is None or self._globe_utc_s is None or self._fix is None:
            return None
        now = _utc(self._globe_utc_s)
        gmst = gmst_rad(now)

        def point(s: State) -> list[float]:
            return [round(c / R_EARTH, 5) for c in eci_to_ecef(s.x, s.y, s.z, gmst)]

        s = propagate(self._coast_state, self._globe_utc_s - self._coast_utc_s)
        s0 = s
        step = -_period_s(self._fix) / _TRAIL_POINTS
        trail = [point(s)]
        for _ in range(_TRAIL_POINTS):
            s = rk4_step(s, step, accel_fn=gravity_accel)
            trail.append(point(s))
        trail.reverse()
        sun = sun_direction_eci(now)
        return {
            "stamp_s": self._clock_mono,  # when this scene was true, for even playback
            "craft": trail[-1],
            "trail": trail,
            "sun": eci_to_ecef(*sun, gmst),
            "view": camera_direction(s0, gmst),
        }

    def _refresh_history(self) -> None:
        """Rebuild the chart columns only when frames were added, and count each change."""
        frames = [hk for hk in self.link.history if 0.0 < hk.utc_s < _MAX_UTC_S]
        ends = (frames[0], frames[-1]) if frames else ()
        key = (float(len(frames)), *(v for hk in ends for v in (hk.tick, hk.utc_s)))
        if key != self._history_key:
            self._history_key = key
            self._history = history_columns(frames)
            self.history_rev += 1

    def snapshot(self, known_rev: int | None = None) -> dict[str, Any]:
        """Everything the page shows. History is the bulk of it, so a page that already has the
        current one (`known_rev`) is not sent it again."""
        link = self.link
        self._refresh_history()
        hk = link.last_hk
        now_utc_s = self._clock_utc_s
        fix = self._fix
        window = None
        if fix is not None and now_utc_s is not None:
            self._refresh_passes(now_utc_s)
            hist_times = self._history["utc_s"]
            last_hist = hist_times[-1] if hist_times else None
            end_s = max(now_utc_s, last_hist) if last_hist is not None else now_utc_s
            window = [end_s - _CHART_ORBITS * _period_s(fix), end_s]
        return {
            "status": {
                "mode": link.mode,
                "warp": link.warp,
                "contact_station": link.contact_station,
                "stale_s": link.stale_seconds(),
                "lost_frames": link.lost_frames,
                "dumping": link.dumping,
                "mission_name": self.mission.name,
                "utc_s": now_utc_s,
                "met_s": (
                    max(0.0, now_utc_s - self.mission.insertion_epoch.timestamp())
                    if now_utc_s is not None
                    else None
                ),
                # Age in spacecraft time: at 100x, 30 s at the desk is 50 min in orbit
                "hk_age_s": max(0.0, now_utc_s - fix.utc_s) if fix and now_utc_s else None,
                "error": self.error,
            },
            "hk": (
                {
                    **{k: _finite(v) for k, v in asdict(hk).items()},
                    "recorder_fill": _finite(round(hk.recorder_frames / p.RECORDER_CAP, 4)),
                }
                if hk is not None
                else None
            ),
            "power": {"net_w": _finite(net_power_w(hk)), "loads": load_split(hk)} if hk else None,
            "orbit": self._orbit(),
            "limits": limit_rows(hk),
            "history": self._history if known_rev != self.history_rev else None,
            "window": window,
            "events": [
                {
                    "num": ev.num,
                    "tick": ev.tick,
                    "utc_s": _finite(ev.utc_s),
                    "event_id": ev.event_id,
                    "limit": ev.limit,
                    "severity": _SEVERITY.get(ev.severity, "info"),
                    "message": format_event(ev),
                }
                for ev in sorted(link.events, key=lambda e: (e.utc_s, e.num))
            ],
            "passes": self._pass_rows(now_utc_s) if now_utc_s is not None else [],
            "radio": self._radio(fix) if fix is not None else None,
            "stations": [_station_row(s, link.contact_station) for s in self.mission.stations],
            "globe": self._globe(),
            "console": [
                {
                    "id": e.id,
                    "utc_s": e.utc_s,
                    "text": e.text,
                    "state": e.state,
                    "response": e.response,
                }
                for e in self.console
            ],
        }


def _station_row(s: GroundStation, contact: str | None) -> dict[str, Any]:
    return {
        "name": s.name,
        "lat_deg": s.lat_deg,
        "lon_deg": s.lon_deg,
        "in_contact": s.name == contact,
    }


# -- web server ----------------------------------------------------------------------------------


def _is_local_origin(origin: str | None) -> bool:
    """Only pages served from this machine may drive the spacecraft (tools send no Origin)."""
    try:
        return origin is None or urlsplit(origin).hostname in ("localhost", "127.0.0.1", "::1")
    except ValueError:  # not a URL at all, such as "http://[bad"
        return False


def create_app(bridge: ConsoleBridge, dist: Path = _WEB_DIST) -> web.Application:
    clients: dict[web.WebSocketResponse, int | None] = {}  # the history revision each page has
    transports: dict[web.WebSocketResponse, asyncio.Transport | None] = {}

    sending: dict[web.WebSocketResponse, asyncio.Task[None]] = {}  # the push loop's, by page

    def prepare(
        targets: Iterable[web.WebSocketResponse],
    ) -> list[tuple[web.WebSocketResponse, Coroutine[Any, Any, None]]]:
        """Build one snapshot per known history and pair each page with its send."""
        texts: dict[int | None, str] = {}  # pages with the same history share one message

        async def send(ws: web.WebSocketResponse, text: str, rev: int) -> None:
            try:
                await asyncio.wait_for(ws.send_str(text), _SEND_TIMEOUT_S)
                if ws in clients:
                    clients[ws] = rev
            except TimeoutError, ConnectionError, RuntimeError:
                clients.pop(ws, None)
                # Drop the connection outright, a polite close would wait on the same full buffer.
                # The page sees it end and reconnects, rather than sitting on old numbers.
                if (transport := transports.get(ws)) is not None:
                    transport.abort()

        sends = []
        for ws in targets:
            known = clients.get(ws)
            if known not in texts:
                snap = bridge.snapshot(known)
                texts[known] = json.dumps(snap, allow_nan=False, separators=(",", ":"))
            sends.append((ws, send(ws, texts[known], bridge.history_rev)))
        return sends

    async def push(ws: web.WebSocketResponse) -> None:
        for _, send in prepare([ws]):
            await send

    async def poll_loop() -> None:
        while True:
            bridge.poll()
            await asyncio.sleep(1.0 / POLL_HZ)

    async def push_loop() -> None:
        while True:
            if clients:
                bridge.poll()  # so the clock is right at this moment, not at the last poll
                # A page still taking its last message is skipped, so it never holds up the others
                for ws, send in prepare([ws for ws in clients if ws not in sending]):
                    task = sending[ws] = asyncio.create_task(send)
                    task.add_done_callback(lambda _, ws=ws: sending.pop(ws, None))
                    task.add_done_callback(_report_crash)
            # Land just after each quarter second, so clocks on the page tick evenly
            period = 1.0 / PUSH_HZ
            await asyncio.sleep(period - time.time() % period + 0.002)

    async def websocket(request: web.Request) -> web.WebSocketResponse:
        if not _is_local_origin(request.headers.get("Origin")):
            raise web.HTTPForbidden(text="cross-origin WebSocket refused")
        ws = web.WebSocketResponse(heartbeat=20.0, max_msg_size=4096)
        await ws.prepare(request)
        clients[ws] = None
        transports[ws] = request.transport
        try:
            await push(ws)
            async for msg in ws:
                if msg.type is WSMsgType.TEXT:
                    bridge.handle_message(msg.data)
                    await push(ws)
        finally:
            clients.pop(ws, None)
            transports.pop(ws, None)
        return ws

    async def index(_: web.Request) -> web.StreamResponse:
        page = dist / "index.html"
        if not page.is_file():
            return web.Response(status=503, text="Console not built. Run: just build-web\n")
        return web.FileResponse(page, headers={"Cache-Control": "no-cache"})

    async def background(app: web.Application) -> AsyncIterator[None]:
        tasks = [asyncio.create_task(poll_loop()), asyncio.create_task(push_loop())]
        for task in tasks:
            task.add_done_callback(_report_crash)
        yield
        tasks += sending.values()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def close_clients(_: web.Application) -> None:
        for ws in list(clients):
            await ws.close(code=WSCloseCode.GOING_AWAY, message=b"server shutdown")

    app = web.Application()
    app.router.add_get("/ws", websocket)
    app.router.add_get("/", index)
    if dist.is_dir():
        app.router.add_static("/", dist)
    app.cleanup_ctx.append(background)
    app.on_shutdown.append(close_clients)
    return app


def _report_crash(task: asyncio.Task[None]) -> None:
    """A dead loop would freeze the page silently, so stop the whole server instead."""
    if not task.cancelled() and (exc := task.exception()) is not None:
        print(f"ground: internal error: {exc!r}", file=sys.stderr)
        raise web.GracefulExit from exc


def main() -> None:
    parser = argparse.ArgumentParser(description="Kestrel web console server")
    parser.add_argument("--mode", choices=("live", "scenario"), default="live")
    parser.add_argument("--warp", type=int, default=1)
    parser.add_argument("--mission", type=Path, default=Path("missions/sso.toml"))
    parser.add_argument(
        "--world-port", type=int, help="attach to a running world.run instead of starting one"
    )
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--no-radio-gate",
        action="store_true",
        help="stream telemetry continuously, ignoring station contact (spawned world only)",
    )
    parser.add_argument(
        "--no-save",
        action="store_true",
        help="leave the saved LIVE state alone: neither load nor save it (spawned world only)",
    )
    args = parser.parse_args()

    mission = MissionConfig.from_file(args.mission)
    with GroundLink(
        args.mission,
        mode=args.mode,
        warp=args.warp,
        world_port=args.world_port,
        radio_gated=not args.no_radio_gate,
        save_state=not args.no_save,
    ) as link:
        print(f"Kestrel console: http://localhost:{args.port}", flush=True)
        # Loopback only: anyone who can reach this port can command the spacecraft
        web.run_app(
            create_app(ConsoleBridge(link, mission)),
            host="127.0.0.1",
            port=args.port,
            print=None,
        )


if __name__ == "__main__":
    main()
