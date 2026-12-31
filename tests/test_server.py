"""Web console bridge: snapshot serialisation, command handling and the WebSocket itself."""

import asyncio
import itertools
import json
import math
import re
import socket
import time
from collections import deque
from collections.abc import Callable
from dataclasses import fields, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from aiohttp import WSMsgType, WSServerHandshakeError, web
from aiohttp.test_utils import TestClient, TestServer

from ground import link as link_module
from ground import server
from ground.link import GroundLink
from ground.server import (
    ConsoleBridge,
    camera_direction,
    create_app,
    format_event,
    limit_rows,
    load_split,
    orbit_readout,
    propagate,
)
from protocol.generated import packets as p
from protocol.generated.packets import Command, CommandAck, Event, Housekeeping
from world.orbit import State
from world.sim import MissionConfig, Simulation
from world.stations import look_angles

MISSION = MissionConfig.from_file(Path("missions/sso.toml"))
STATE_FIELDS = ("x_m", "y_m", "z_m", "vx_m_s", "vy_m_s", "vz_m_s")
START = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)


def make_hk(tick: int = 1, **changes: Any) -> Housekeeping:
    """Housekeeping on the mission orbit, with quiet values for everything else."""
    s = Simulation(MISSION, mode="scenario").state
    hk = Housekeeping(**{f.name: 0 for f in fields(Housekeeping)})
    values = {
        "tick": tick,
        "utc_s": START.timestamp() + tick,
        "x_m": s.x,
        "y_m": s.y,
        "z_m": s.z,
        "vx_m_s": s.vx,
        "vy_m_s": s.vy,
        "vz_m_s": s.vz,
        "period_s": 5_700.0,
        "battery_soc": 0.9,
        "array_power_w": 300.0,
        "load_power_w": 60.0,
        "shunted_power_w": 40.0,
    }
    return replace(hk, **(values | changes))


class FakeLink:
    """GroundLink's public surface without sockets or a child process."""

    def __init__(self) -> None:
        self.mode = "scenario"
        self.warp = 100
        self.contact_station: str | None = None
        self.last_hk: Housekeeping | None = make_hk()
        self.lost_frames = 0
        self.history = [make_hk(1), make_hk(31)]
        self.events: deque[Event] = deque()
        self.acks: deque[CommandAck] = deque()
        self.dumping = False
        self.dump_records = 0
        self.sent: list[tuple[int, float]] = []
        self.sent_u64: list[int] = []
        self.poll_error: str | None = None

    def poll(self) -> bool:
        if self.poll_error:
            raise RuntimeError(self.poll_error)
        return False

    def stale_seconds(self) -> float:
        return 1.5

    def send_command(self, cmd_id: int, arg_u64: int = 0, arg_f64: float = 0.0) -> int:
        self.sent.append((cmd_id, arg_f64))
        self.sent_u64.append(arg_u64)
        return len(self.sent)

    def start_dump(self, since_utc: float = 0.0) -> bool:
        if self.dumping:
            return False
        self.dumping = True
        self.sent.append((p.CMD_DUMP_STORED, since_utc))
        return True

    def set_warp(self, warp: int) -> None:
        self.warp = warp

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.last_hk = None


class Clock:
    def __init__(self) -> None:
        self.t = 1_000.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def link() -> FakeLink:
    return FakeLink()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def bridge(link: FakeLink, clock: Clock) -> ConsoleBridge:
    bridge = ConsoleBridge(link, MISSION, now_mono=clock)  # type: ignore[arg-type]
    bridge.poll()
    return bridge


def send(bridge: ConsoleBridge, **msg: Any) -> dict[str, Any]:
    """Send one browser message and return the newest console entry."""
    bridge.handle_message(json.dumps(msg))
    rows = bridge.snapshot()["console"]
    return rows[-1] if rows else {}


# -- snapshot ------------------------------------------------------------------------------------


def test_snapshot_is_strict_json_with_every_section(bridge: ConsoleBridge) -> None:
    snap = json.loads(json.dumps(bridge.snapshot(), allow_nan=False))
    assert {
        "status", "hk", "history", "events", "passes", "radio", "console",
    } <= snap.keys()  # fmt: skip
    assert snap["status"]["mission_name"] == MISSION.name
    assert snap["status"]["stale_s"] == 1.5
    assert snap["hk"]["x_m"] == pytest.approx(make_hk().x_m)
    assert snap["history"]["tick"] == [1, 31]
    assert snap["history"]["net_power_w"] == [200.0, 200.0]
    assert all(len(column) == 2 for column in snap["history"].values())


def test_snapshot_before_any_telemetry(link: FakeLink) -> None:
    link.last_hk, link.history = None, []
    bridge = ConsoleBridge(link, MISSION)  # type: ignore[arg-type]
    bridge.poll()
    snap = bridge.snapshot()
    assert snap["hk"] is snap["power"] is snap["orbit"] is snap["globe"] is snap["radio"] is None
    assert snap["passes"] == []


def test_non_finite_reading_becomes_null(link: FakeLink, bridge: ConsoleBridge) -> None:
    link.last_hk = make_hk(bus_temp_c=math.nan)
    link.history = [link.last_hk]
    bridge.poll()
    snap = json.loads(json.dumps(bridge.snapshot(), allow_nan=False))
    assert snap["hk"]["bus_temp_c"] is None
    assert snap["history"]["bus_temp_c"] == [None]


def test_orbit_matches_the_mission_and_the_telemetry(bridge: ConsoleBridge) -> None:
    sim = Simulation(MISSION, mode="scenario")
    readout = orbit_readout(sim.state, sim.utc.timestamp())
    truth = sim.sense(0)
    assert readout["inclination_deg"] == pytest.approx(MISSION.inclination_deg, abs=0.05)
    for name in ("alt_m", "speed_m_s", "lat_deg", "lon_deg"):
        assert readout[name] == pytest.approx(getattr(truth, name))
    assert readout["in_eclipse"] == (not truth.sun_visible)


def test_orbit_is_predicted_from_the_last_frame_out_of_contact(
    link: FakeLink, bridge: ConsoleBridge, clock: Clock
) -> None:
    hk = link.last_hk
    assert hk is not None
    before = bridge.snapshot()["orbit"]
    assert before["source"] == "predicted"
    clock.t += 10.0  # 1,000 s of flight at 100x, with nothing received
    bridge.poll()
    after = bridge.snapshot()["orbit"]
    expected = propagate(State(hk.x_m, hk.y_m, hk.z_m, hk.vx_m_s, hk.vy_m_s, hk.vz_m_s), 1_000.0)
    assert after["utc_s"] - before["utc_s"] == pytest.approx(1_000.0)
    assert after["position_m"] == pytest.approx((expected.x, expected.y, expected.z), abs=0.1)
    assert bridge.snapshot()["hk"]["x_m"] == hk.x_m  # telemetry itself is never made up

    clock.t += 2 * 864.0  # two days
    bridge.poll()
    assert bridge.snapshot()["orbit"]["source"] == "stale"
    link.contact_station = "Svalbard"
    assert bridge.snapshot()["orbit"]["source"] == "telemetry"


def test_clock_runs_at_warp_between_frames(bridge: ConsoleBridge, clock: Clock) -> None:
    clock.t += 3.0
    bridge.poll()
    status = bridge.snapshot()["status"]
    assert status["hk_age_s"] == pytest.approx(300.0)
    assert status["utc_s"] == pytest.approx(make_hk().utc_s + 300.0)


def test_globe_trail_is_one_orbit_ending_at_the_craft(bridge: ConsoleBridge) -> None:
    globe = bridge.snapshot()["globe"]
    assert globe["craft"] == globe["trail"][-1]
    # Drawn in one frozen frame, so an orbit nearly closes on itself
    assert math.dist(globe["trail"][0], globe["trail"][-1]) < 0.03


def test_globe_moves_evenly_while_frames_jitter(
    link: FakeLink, bridge: ConsoleBridge, clock: Clock
) -> None:
    """At 100x, a frame 40 ms late is 4 s of flight: the globe must not stutter with it."""
    start = make_hk().utc_s
    positions = []
    for i in range(1, 60):
        clock.t += 0.05
        late = 0.04 if i % 3 == 0 else 0.0
        elapsed = 100.0 * (0.05 * i - late)
        state = propagate(State(*(getattr(make_hk(), n) for n in STATE_FIELDS)), elapsed)
        link.last_hk = make_hk(
            tick=i, utc_s=start + elapsed, **dict(zip(STATE_FIELDS, state, strict=True))
        )
        bridge.poll()
        positions.append(bridge.snapshot()["globe"]["craft"])
    steps = [math.dist(a, b) for a, b in itertools.pairwise(positions[20:])]
    assert max(steps) / min(steps) < 1.3


def test_pass_in_progress_keeps_its_rise_and_reports_radio(
    link: FakeLink, bridge: ConsoleBridge
) -> None:
    first = bridge.snapshot()["passes"][0]
    assert first["label"] is None
    assert first["countdown_s"] > 0

    # Move to the middle of that pass: fresh telemetry, contact up
    hk = make_hk()
    middle = (first["aos_utc_s"] + first["los_utc_s"]) / 2
    state = propagate(bridge._coast_state, middle - hk.utc_s)  # type: ignore[arg-type]
    names = ("x_m", "y_m", "z_m", "vx_m_s", "vy_m_s", "vz_m_s")
    values = (state.x, state.y, state.z, state.vx, state.vy, state.vz)
    link.last_hk = make_hk(tick=9, utc_s=middle, **dict(zip(names, values, strict=True)))
    link.contact_station = first["station"]
    bridge.poll()
    snap = bridge.snapshot()

    now = snap["passes"][0]
    assert now["label"] == "Now"
    assert now["aos_utc_s"] == pytest.approx(first["aos_utc_s"], abs=2.0)
    assert now["countdown_s"] == pytest.approx(first["los_utc_s"] - middle, abs=3.0)
    station = next(s for s in MISSION.stations if s.name == first["station"])
    expected = look_angles(state, datetime.fromtimestamp(middle, UTC), station)
    assert snap["radio"]["elevation_deg"] == pytest.approx(expected.elevation_deg)
    assert snap["radio"]["range_m"] == pytest.approx(expected.range_m)

    link.contact_station = None
    assert bridge.snapshot()["radio"] is None


@pytest.mark.parametrize(
    ("event_id", "limit", "value", "text"),
    [
        (p.EVENT_ECLIPSE_ENTER, 0, 0.987, "Eclipse entry"),
        (p.EVENT_BAT_HEATER_ON, 0, 4.96, "Battery heater on"),
        (p.EVENT_S_BAND_ON, 0, 0.0, "S-band on"),
        (p.EVENT_S_BAND_OFF, 0, 0.0, "S-band off"),
        (p.EVENT_X_BAND_ON, 0, 0.0, "X-band on"),
        (p.EVENT_X_BAND_OFF, 0, 0.0, "X-band off"),
        (p.EVENT_LIMIT_RED, p.LIMIT_BUS_TEMP_RED, 52.04, "Red limit: bus temperature 52.0 °C"),
        (p.EVENT_LIMIT_YELLOW, p.LIMIT_BAT_SOC_YELLOW, 0.29, "Yellow limit: battery charge 29.0 %"),
        (
            p.EVENT_LIMIT_CLEARED,
            p.LIMIT_BAT_TEMP_RED,
            0.6,
            "Red limit cleared: battery temperature 0.6 °C",
        ),
        (
            p.EVENT_LIMIT_RED,
            p.LIMIT_TANK_TEMP_RED,
            math.nan,
            "Red limit: tank temperature no reading",
        ),
        (99, 0, 1.0, "Event 99 (1.00)"),
    ],
)
def test_format_event(event_id: int, limit: int, value: float, text: str) -> None:
    ev = Event(1, 0.0, event_id, p.SEV_INFO, limit, value, 1)
    assert format_event(ev) == text


def test_limit_table_matches_flight_software() -> None:
    source = Path("fsw/src/limits.cpp").read_text()
    # charge_limit(LIMIT_*, low, clear_low) and temp_limit(LIMIT_*, low, high)
    table = re.findall(r"_limit\(LIMIT_(\w+), (-?[\d.]+), (-?[\d.]+)\)", source)
    onboard = {name: (float(low), float(second)) for name, low, second in table}
    assert len(onboard) == 8
    rows = {r["key"]: r for r in limit_rows(None)}
    for level in ("yellow", "red"):
        assert rows["battery_soc"][f"{level}_low"] == onboard[f"BAT_SOC_{level.upper()}"][0]
        for key, prefix in (("battery", "BAT"), ("bus", "BUS"), ("tank", "TANK")):
            name = f"{prefix}_TEMP_{level.upper()}"
            assert (rows[key][f"{level}_low"], rows[key][f"{level}_high"]) == onboard[name], name


def test_limit_state_comes_from_onboard_flags() -> None:
    rows = {r["key"]: r["state"] for r in limit_rows(make_hk(limit_flags=p.LIMIT_BUS_TEMP_YELLOW))}
    assert rows["bus"] == "yellow"
    assert rows["tank"] == "ok"


# -- commands ------------------------------------------------------------------------------------


@pytest.mark.parametrize("cmd", ["PING", "TIME_SYNC", "DUMP_STORED"])
def test_command_without_contact_is_answered_not_sent(
    link: FakeLink, bridge: ConsoleBridge, cmd: str
) -> None:
    entry = send(bridge, type="command", cmd=cmd)
    assert entry["state"] == "no_contact"
    assert "No Contact" in entry["response"]
    assert link.sent == []


def test_acks_are_matched_by_sequence_number(link: FakeLink, bridge: ConsoleBridge) -> None:
    link.contact_station = "Svalbard"
    assert send(bridge, type="command", cmd="ping")["state"] == "pending"
    send(bridge, type="command", cmd="TIME_SYNC", arg_f64=42.0)
    assert link.sent == [(p.CMD_PING, 0.0), (p.CMD_TIME_SYNC, 42.0)]

    # Both acks land in one poll, along with one from an internal dump page
    link.acks.extend(
        [
            CommandAck(seq_id=77, cmd_id=p.CMD_DUMP_STORED, status=p.ACK_OK, value=64.0),
            CommandAck(seq_id=2, cmd_id=p.CMD_TIME_SYNC, status=p.ACK_OK, value=-12.0),
            CommandAck(seq_id=1, cmd_id=p.CMD_PING, status=p.ACK_REJECTED, value=0.0),
        ]
    )
    bridge.poll()
    ping, sync = bridge.snapshot()["console"]
    assert ping["state"] == "rejected"
    assert sync["state"] == "ok"
    assert "-12 ms" in sync["response"]


def test_time_sync_defaults_to_mission_time(link: FakeLink, bridge: ConsoleBridge) -> None:
    link.contact_station = "Svalbard"
    send(bridge, type="command", cmd="TIME_SYNC")
    assert link.sent == [(p.CMD_TIME_SYNC, pytest.approx(make_hk().utc_s))]


def test_dump_reports_progress_and_refuses_a_second(link: FakeLink, bridge: ConsoleBridge) -> None:
    link.contact_station = "Svalbard"
    send(bridge, type="command", cmd="DUMP_STORED")
    assert send(bridge, type="command", cmd="DUMP_STORED")["state"] == "error"
    link.dump_records = 128
    bridge.poll()
    assert "128" in bridge.snapshot()["console"][0]["response"]
    link.dumping, link.dump_records = False, 200
    bridge.poll()
    first = bridge.snapshot()["console"][0]
    assert (first["state"], first["response"]) == ("ok", "200 Records")


def test_unanswered_command_times_out(link: FakeLink, bridge: ConsoleBridge, clock: Clock) -> None:
    link.contact_station = "Svalbard"
    send(bridge, type="command", cmd="PING")
    clock.t += 6.0
    bridge.poll()
    assert bridge.snapshot()["console"][0]["state"] == "timeout"


@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        "[]",
        '{"type":"command"}',
        '{"type":"command","cmd":"SELF_DESTRUCT"}',
        '{"type":"command","cmd":"PING","arg_f64":"1"}',
        '{"type":"command","cmd":"PING","arg_f64":NaN}',
        '{"type":"ctrl","warp":7}',
        '{"type":"ctrl","warp":true}',
        '{"type":"ctrl","mode":"turbo"}',
    ],
)
def test_bad_messages_are_reported_and_change_nothing(
    link: FakeLink, bridge: ConsoleBridge, raw: str
) -> None:
    link.contact_station = "Svalbard"
    bridge.handle_message(raw)
    assert bridge.snapshot()["console"][-1]["state"] == "error"
    assert (link.sent, link.mode, link.warp) == ([], "scenario", 100)


def test_ctrl_sets_warp_in_scenario_only(link: FakeLink, bridge: ConsoleBridge) -> None:
    send(bridge, type="ctrl", warp=1000)
    assert link.warp == 1000
    send(bridge, type="ctrl", mode="live")
    assert link.mode == "live"
    send(bridge, type="ctrl", warp=10)
    assert link.warp == 1000


def test_world_failure_is_shown_not_raised(link: FakeLink, bridge: ConsoleBridge) -> None:
    link.poll_error = "world process exited unexpectedly"
    bridge.poll()
    bridge.poll()
    assert "exited" in bridge.snapshot()["status"]["error"]


# -- WebSocket -----------------------------------------------------------------------------------


def test_websocket_pushes_snapshots_and_answers_commands(
    bridge: ConsoleBridge, tmp_path: Path
) -> None:
    async def scenario() -> None:
        async with TestClient(TestServer(create_app(bridge, tmp_path))) as client:
            async with client.ws_connect("/ws", origin="http://localhost:8765") as ws:
                assert (await ws.receive_json(timeout=2))["console"] == []
                await ws.send_json({"type": "command", "cmd": "PING"})
                rows: list[dict[str, Any]] = []
                for _ in range(5):
                    rows = (await ws.receive_json(timeout=2))["console"]
                    if rows:
                        break
                assert [r["state"] for r in rows] == ["no_contact"]
            for origin in ("https://example.com", "http://[bad"):
                with pytest.raises(WSServerHandshakeError) as refused:
                    await client.ws_connect("/ws", origin=origin)
                assert refused.value.status == 403
            assert (await client.get("/")).status == 503  # not built

    asyncio.run(scenario())


@pytest.mark.integration
def test_bridge_against_real_world_and_fsw() -> None:
    """Commands reach the flight software and their acks come back to the console."""
    with GroundLink(Path("missions/sso.toml"), mode="scenario", warp=10, radio_gated=False) as link:
        bridge = ConsoleBridge(link, MISSION)

        def wait(done: Any) -> None:
            deadline = time.monotonic() + 8.0
            while not done() and time.monotonic() < deadline:
                bridge.poll()
                time.sleep(0.02)
            assert done()

        wait(lambda: link.last_hk is not None and link.contact_station and not link.dumping)
        for cmd in ("PING", "TIME_SYNC", "DUMP_STORED"):
            bridge.handle_message(json.dumps({"type": "command", "cmd": cmd}))
        wait(lambda: all(e.state != "pending" for e in bridge.console))
        assert [e.state for e in bridge.console] == ["ok", "ok", "ok"]
        assert "Record" in bridge.console[-1].response
        json.dumps(bridge.snapshot(), allow_nan=False)


def test_history_is_sent_only_when_it_changes(link: FakeLink, bridge: ConsoleBridge) -> None:
    assert bridge.snapshot()["history"] is not None
    rev = bridge.history_rev
    assert bridge.snapshot(rev)["history"] is None
    link.history = [*link.history, make_hk(61)]
    assert bridge.snapshot(rev)["history"]["tick"] == [1, 31, 61]


@pytest.mark.parametrize("inclination_deg", [0.0, 51.6, 97.5])
def test_camera_turns_evenly_with_the_craft_in_view(inclination_deg: float) -> None:
    i = math.radians(inclination_deg)
    r, v = 6.9e6, 7.6e3
    views = []
    for k in range(361):
        c, s = math.cos(math.radians(k)), math.sin(math.radians(k))
        state = State(
            r * c, r * s * math.cos(i), r * s * math.sin(i),
            -v * s, v * c * math.cos(i), v * c * math.sin(i),
        )  # fmt: skip
        view = camera_direction(state, 0.0)
        craft = (state.x / r, state.y / r, state.z / r)
        assert sum(a * b for a, b in zip(view, craft, strict=True)) > math.cos(math.radians(50))
        views.append(view)
    steps = [math.degrees(math.dist(a, b)) for a, b in itertools.pairwise(views)]
    assert max(steps) < 1.7  # per degree flown; straight above the craft it peaks near 7


@pytest.mark.parametrize(
    ("load_w", "battery_on", "tank_on", "expected"),
    [
        (60.0, 0, 0, (60.0, 0.0, 0.0, 0.0)),
        (75.0, 1, 0, (60.0, 0.0, 15.0, 0.0)),
        (110.0, 1, 1, (60.0, 25.0, 15.0, 10.0)),
        (85.0, 1, 1, (60.0, 0.0, 15.0, 10.0)),
        (85.0, 0, 0, (60.0, 25.0, 0.0, 0.0)),
        (60.0, 1, 0, (60.0, 0.0, 0.0, 0.0)),  # switched on, not drawing yet
        (75.0, 0, 0, (75.0, 0.0, 0.0, 0.0)),  # switched off, still drawing
    ],
)
def test_load_split_adds_up_to_the_measured_load(
    load_w: float, battery_on: int, tank_on: int, expected: tuple[float, ...]
) -> None:
    hk = replace(
        make_hk(), load_power_w=load_w, battery_heater_on=battery_on, tank_heater_on=tank_on
    )
    split = load_split(hk)
    assert tuple(split.values()) == pytest.approx(expected)
    assert sum(split.values()) == pytest.approx(load_w)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "name", [f.name for f in fields(Housekeeping) if f.type in (float, "float")]
)
@pytest.mark.parametrize("bad", [math.nan, math.inf, 0.0, 1e300])
def test_one_broken_reading_never_stops_the_console(
    link: FakeLink, bridge: ConsoleBridge, clock: Clock, name: str, bad: float
) -> None:
    good = link.last_hk
    assert good is not None
    link.contact_station = "Svalbard"
    link.last_hk = replace(good, tick=2, **({"utc_s": good.utc_s + 1.0} | {name: bad}))
    link.history = [good, link.last_hk]
    snap: dict[str, Any] = {}
    for _ in range(3):
        clock.t += 0.25
        bridge.poll()
        snap = json.loads(json.dumps(bridge.snapshot(), allow_nan=False))
    # The ground flies on from the last position it could believe
    assert snap["orbit"]["alt_m"] == pytest.approx(525_000.0, abs=30_000.0)


def test_console_waits_when_the_first_position_is_broken(
    link: FakeLink, bridge: ConsoleBridge
) -> None:
    link.last_hk = None
    bridge.poll()
    link.last_hk = make_hk(x_m=math.nan)
    bridge.poll()
    snap = json.loads(json.dumps(bridge.snapshot(), allow_nan=False))
    assert snap["orbit"] is snap["globe"] is None
    assert snap["hk"]["x_m"] is None


def test_page_that_stops_reading_is_disconnected(
    bridge: ConsoleBridge, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Otherwise it would sit on old numbers forever: closing it makes the page reconnect."""
    monkeypatch.setattr(server, "_SEND_TIMEOUT_S", 0.05)
    send_str = web.WebSocketResponse.send_str
    sent = itertools.count()

    async def stall(self: web.WebSocketResponse, data: str, compress: int | None = None) -> None:
        if next(sent) >= 1:
            await asyncio.sleep(60.0)
        await send_str(self, data, compress)

    monkeypatch.setattr(web.WebSocketResponse, "send_str", stall)

    async def scenario() -> None:
        async with (
            TestClient(TestServer(create_app(bridge, tmp_path))) as client,
            client.ws_connect("/ws") as ws,
        ):
            assert (await ws.receive(timeout=2)).type is WSMsgType.TEXT
            closed = (WSMsgType.CLOSE, WSMsgType.CLOSED, WSMsgType.ERROR)
            assert (await ws.receive(timeout=2)).type in closed

    asyncio.run(scenario())


def test_page_that_stops_reading_does_not_hold_up_the_others(
    bridge: ConsoleBridge, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every page has its own send, so a frozen tab costs nobody else an update."""
    monkeypatch.setattr(server, "_SEND_TIMEOUT_S", 5.0)
    send_str = web.WebSocketResponse.send_str
    frozen: list[web.WebSocketResponse] = []

    async def stall(self: web.WebSocketResponse, data: str, compress: int | None = None) -> None:
        if not frozen:
            frozen.append(self)  # the first page to connect
        elif self is frozen[0]:
            await asyncio.sleep(60.0)
        await send_str(self, data, compress)

    monkeypatch.setattr(web.WebSocketResponse, "send_str", stall)

    async def scenario() -> None:
        async with (
            TestClient(TestServer(create_app(bridge, tmp_path))) as client,
            client.ws_connect("/ws") as stuck,
        ):
            await stuck.receive(timeout=2)
            await asyncio.sleep(0.5)  # the push loop is now waiting on the frozen page
            async with client.ws_connect("/ws") as healthy:
                for _ in range(4):
                    assert (await healthy.receive(timeout=1)).type is WSMsgType.TEXT

    asyncio.run(scenario())


# -- downloads -----------------------------------------------------------------------------------


@pytest.mark.parametrize("lost", ["middle", "last", "last and STATUS"])
def test_live_packet_does_not_hide_one_lost_from_a_download(lost: str) -> None:
    """Live events count towards the page, so only the sequence counts show the gap."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as world:
        world.bind(("127.0.0.1", 0))
        world.settimeout(2.0)
        with GroundLink(Path("missions/sso.toml"), world_port=world.getsockname()[1]) as ground:
            page = world.recvfrom(1024)[1]

            def next_dump() -> Command:
                while True:
                    if isinstance(cmd := decode_any_or_none(world.recv(1024)), Command):
                        return cmd

            def event(tick: int, seq: int) -> None:
                ev = Event(tick, float(tick), p.EVENT_S_BAND_OFF, p.SEV_INFO, 0, 0.0, tick)
                world.sendto(ev.encode(seq=seq), page)

            def finish(cmd: Command, next_event_seq: int | None) -> None:
                if next_event_seq is not None:
                    status = f"STATUS 1 scenario 1 Svalbard 0 {next_event_seq}"
                    world.sendto(status.encode(), page)
                ack = CommandAck(cmd.seq_id, cmd.cmd_id, p.ACK_OK, 2.0)
                world.sendto(ack.encode(), page)

            world.sendto(b"STATUS 1 scenario 1 Svalbard 0 0", page)
            poll_until(ground, lambda: ground.dumping)
            first = next_dump()
            event(900, seq=0)  # live
            if lost == "middle":
                event(11, seq=2)
            else:
                event(10, seq=1)
            finish(first, next_event_seq=None if "STATUS" in lost else 3)
            poll_until(ground, lambda: ground.last_ack is not None)
            assert ground.dumping  # not taken as complete

            again = next_dump()
            assert again.arg_f64 == first.arg_f64
            event(10, seq=3)
            event(11, seq=4)
            finish(again, next_event_seq=5)
            if "STATUS" in lost:  # the gap only shows now, so this page is asked for once more
                assert ground._dump is not None
                sent = ground._dump.seq_id
                poll_until(ground, lambda: ground._dump is not None and ground._dump.seq_id != sent)
                last = next_dump()
                assert last.arg_f64 == first.arg_f64
                event(10, seq=5)
                event(11, seq=6)
                finish(last, next_event_seq=7)
            poll_until(ground, lambda: not ground.dumping)
            assert {ev.tick for ev in ground.events} == {10, 11, 900}


@pytest.mark.parametrize("kind", ["frame", "event"])
def test_live_loss_is_fetched_from_onboard_storage(kind: str) -> None:
    """A gap in the live stream asks for everything since the last good frame."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as world:
        world.bind(("127.0.0.1", 0))
        world.settimeout(2.0)
        with GroundLink(Path("missions/sso.toml"), world_port=world.getsockname()[1]) as ground:
            page = world.recvfrom(1024)[1]

            def next_dump() -> Command:
                while True:
                    if isinstance(cmd := decode_any_or_none(world.recv(1024)), Command):
                        return cmd

            world.sendto(b"STATUS 1 scenario 1 Svalbard 0 0", page)
            poll_until(ground, lambda: ground.dumping)
            opening = next_dump()
            ack = CommandAck(opening.seq_id, opening.cmd_id, p.ACK_OK, 0.0)
            world.sendto(ack.encode(), page)
            poll_until(ground, lambda: not ground.dumping)

            world.sendto(make_hk(30, utc_s=1_030.0).encode(seq=0), page)
            world.sendto(b"STATUS 1 scenario 1 Svalbard 1 0", page)  # all well up to here
            if kind == "frame":  # sequence 1 is lost
                world.sendto(make_hk(90, utc_s=1_090.0).encode(seq=2), page)
            else:  # event 0 is lost, and a later frame arrives before STATUS shows it
                world.sendto(make_hk(90, utc_s=1_090.0).encode(seq=1), page)
                world.sendto(b"STATUS 1 scenario 1 Svalbard 2 1", page)
            poll_until(ground, lambda: ground.dumping)
            again = next_dump()
            assert (again.arg_f64, again.arg_u64) == (1_030.0, 0)


def test_unanswered_page_still_asks_for_events_that_were_lost(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Later pages carry frames only, unless an event went missing in the meantime."""
    monkeypatch.setattr(link_module, "_DUMP_RETRY_S", 0.05)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as world:
        world.bind(("127.0.0.1", 0))
        world.settimeout(2.0)
        with GroundLink(Path("missions/sso.toml"), world_port=world.getsockname()[1]) as ground:
            page = world.recvfrom(1024)[1]
            world.sendto(b"STATUS 1 scenario 1 Svalbard 0 0", page)
            poll_until(ground, lambda: ground.dumping)
            ground._request_dump_page(500.0, hk_only=True)
            ev = Event(600, 600.0, p.EVENT_S_BAND_OFF, p.SEV_INFO, 0, 0.0, 2)
            world.sendto(ev.encode(seq=1), page)  # sequence 0 is lost
            poll_until(ground, lambda: len(ground.events) == 1)
            time.sleep(0.06)  # no ack: the page is asked for again
            ground.poll()
            assert ground._dump is not None
            assert (ground._dump.since_utc, ground._dump.hk_only) == (500.0, False)


def test_missing_the_gap_between_two_passes_still_starts_a_download() -> None:
    """STATUS counts passes, in case the gap was lost or too quick to see."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as world:
        world.bind(("127.0.0.1", 0))
        world.settimeout(2.0)
        with GroundLink(Path("missions/sso.toml"), world_port=world.getsockname()[1]) as ground:
            page = world.recvfrom(1024)[1]
            world.sendto(b"STATUS 1 scenario 1 Svalbard 0 0 1", page)
            poll_until(ground, lambda: ground.dumping)
            ground._clear_dump()
            world.sendto(make_hk(30, utc_s=1_030.0).encode(seq=0), page)
            world.sendto(b"STATUS 1 scenario 1 Svalbard 1 0 1", page)
            poll_until(ground, lambda: ground._last_contact_utc == 1_030.0)
            world.sendto(make_hk(9_000, utc_s=9_000.0).encode(seq=1), page)
            world.sendto(b"STATUS 1 scenario 1 Svalbard 2 0 2", page)
            poll_until(ground, lambda: ground.dumping)
            assert ground._dump is not None
            assert ground._dump.since_utc == 1_030.0


def test_identical_commands_in_one_second_show_as_two_events() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as world:
        world.bind(("127.0.0.1", 0))
        world.settimeout(2.0)
        with GroundLink(Path("missions/sso.toml"), world_port=world.getsockname()[1]) as ground:
            page = world.recvfrom(1024)[1]
            for num in (7, 8, 7):  # the last one is the first again, from a download
                ev = Event(5, 5.0, p.EVENT_CMD_RECEIVED, p.SEV_INFO, 0, float(p.CMD_PING), num)
                world.sendto(ev.encode(), page)
            world.sendto(make_hk(6).encode(), page)
            poll_until(ground, lambda: ground.last_hk is not None)
            assert [ev.num for ev in ground.events] == [7, 8]


def test_repeated_or_late_frames_are_not_counted_as_lost() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as world:
        world.bind(("127.0.0.1", 0))
        world.settimeout(2.0)
        with GroundLink(Path("missions/sso.toml"), world_port=world.getsockname()[1]) as ground:
            page = world.recvfrom(1024)[1]
            for tick, seq in enumerate((0x3FFE, 0x3FFF, 0x3FFF, 0, 0x3FFE, 1, 3)):
                world.sendto(make_hk(tick).encode(seq=seq), page)
            poll_until(ground, lambda: ground.last_hk is not None and ground.last_hk.tick == 6)
            assert ground.lost_frames == 1  # only sequence 2 is missing


def test_dump_from_a_future_time_does_not_block_later_downloads() -> None:
    """The checkpoint only moves with frames received, never with the time asked for."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as world:
        world.bind(("127.0.0.1", 0))
        world.settimeout(2.0)
        with GroundLink(Path("missions/sso.toml"), world_port=world.getsockname()[1]) as ground:
            page = world.recvfrom(1024)[1]

            def next_dump() -> Command:
                while True:
                    if isinstance(cmd := decode_any_or_none(world.recv(1024)), Command):
                        return cmd

            def answer(cmd: Command, frames: list[Housekeeping]) -> None:
                for hk in frames:
                    world.sendto(hk.encode(), page)
                world.sendto(f"STATUS 1 scenario 1 Svalbard {len(frames)} 0".encode(), page)
                ack = CommandAck(cmd.seq_id, cmd.cmd_id, p.ACK_OK, float(len(frames)))
                world.sendto(ack.encode(), page)
                poll_until(ground, lambda: not ground.dumping)

            def contact(station: str) -> None:
                world.sendto(f"STATUS 1 scenario 1 {station}".encode(), page)
                poll_until(ground, lambda: (ground.contact_station or "none") == station)

            contact("Svalbard")
            answer(next_dump(), [make_hk(1, utc_s=1_000.0)])
            assert ground.start_dump(9e14)
            answer(next_dump(), [])
            contact("none")
            contact("Svalbard")
            assert next_dump().arg_f64 == 1_000.0


def test_ground_waits_for_the_session_it_last_asked_for() -> None:
    """Sessions started by earlier mode requests are passed over, telemetry and all."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as world:
        world.bind(("127.0.0.1", 0))
        world.settimeout(2.0)
        with GroundLink(Path("missions/sso.toml"), world_port=world.getsockname()[1]) as ground:
            page = world.recvfrom(1024)[1]

            def session(sid: int, mode: str, tick: int) -> None:
                world.sendto(f"STATUS {sid} {mode} 1 none".encode(), page)
                world.sendto(make_hk(tick, utc_s=1_000.0 + tick).encode(seq=tick), page)

            last_id = 0xFFFF_FFFE  # session ids wrap round
            session(last_id, "scenario", 1)
            poll_until(ground, lambda: ground.last_hk is not None)
            for mode in ("live", "scenario", "live"):
                ground.set_mode(mode)
            session(last_id, "scenario", 2)
            session(last_id + 1, "live", 3)
            session(0, "scenario", 4)
            session(1, "live", 5)
            poll_until(ground, lambda: ground.last_hk is not None)
            assert ground.last_hk is not None and ground.last_hk.tick == 5
            assert ground.mode == "live"
            assert ground.lost_frames == 0


def test_lost_mode_request_is_sent_again(monkeypatch: pytest.MonkeyPatch) -> None:
    """If the old session keeps answering, world never got the request."""
    monkeypatch.setattr(link_module, "_MODE_LOST_S", 0.05)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as world:
        world.bind(("127.0.0.1", 0))
        world.settimeout(2.0)
        with GroundLink(Path("missions/sso.toml"), world_port=world.getsockname()[1]) as ground:
            page = world.recvfrom(1024)[1]

            def next_mode_request() -> bytes:
                while not (raw := world.recv(1024)).startswith(b"CTRL mode"):
                    pass
                return raw

            world.sendto(b"STATUS 7 live 1 none", page)
            poll_until(ground, lambda: ground._session_id == 7)
            ground.set_mode("scenario")
            next_mode_request()  # lost on the way

            for _ in range(2):
                world.sendto(b"STATUS 7 live 1 none", page)
                time.sleep(0.02)
                ground.poll()
                time.sleep(0.06)
            assert next_mode_request() == b"CTRL mode scenario"
            assert ground.mode == "scenario"
            world.sendto(b"STATUS 8 scenario 100 none", page)
            poll_until(ground, lambda: not ground._awaiting_session)

            # World froze: answers from before and after the silence are not a lost request
            monkeypatch.setattr(link_module, "_HEARTBEAT_INTERVAL_S", 0.02)
            ground.set_mode("live")
            next_mode_request()
            for _ in range(2):
                world.sendto(b"STATUS 8 scenario 100 none", page)
                time.sleep(0.02)
                ground.poll()
                time.sleep(0.06)
            world.settimeout(0.05)
            with pytest.raises(TimeoutError):
                next_mode_request()
            world.settimeout(2.0)
            world.sendto(b"STATUS 9 live 1 none", page)
            poll_until(ground, lambda: not ground._awaiting_session)
            monkeypatch.setattr(link_module, "_HEARTBEAT_INTERVAL_S", 1.0)

            # World restarted in the right mode, with a session id that looks older
            ground.set_mode("scenario")
            for _ in range(2):
                world.sendto(b"STATUS 3 scenario 100 none", page)
                time.sleep(0.02)
                ground.poll()
                time.sleep(0.06)
            assert not ground._awaiting_session


def decode_any_or_none(raw: bytes) -> object:
    try:
        return p.decode_any(raw)
    except ValueError:
        return None  # "hello" and "ping" are plain text


def poll_until(ground: GroundLink, done: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 2.0
    while not done():
        assert time.monotonic() < deadline
        ground.poll()
        time.sleep(0.001)


def test_format_lifecycle_and_command_events() -> None:
    assert format_event(Event(1, 100.0, p.EVENT_FSW_STARTED, p.SEV_INFO, 0, 0.0, 1)) == (
        "Software started"
    )
    assert format_event(Event(1, 100.0, p.EVENT_FSW_STARTED, p.SEV_INFO, 0, 108_000.0, 1)) == (
        "Software started"
    )
    assert format_event(Event(1, 100.0, p.EVENT_FSW_RESTORED, p.SEV_INFO, 0, 125.0, 1)) == (
        "Software restored"
    )
    assert (
        format_event(
            Event(1, 100.0, p.EVENT_CMD_RECEIVED, p.SEV_INFO, 0, float(p.CMD_SET_HEATER), 1)
        )
        == "SET_HEATER accepted"
    )
    assert (
        format_event(
            Event(1, 100.0, p.EVENT_CMD_REJECTED, p.SEV_YELLOW, 0, float(p.CMD_CLEAR_RECORDER), 1)
        )
        == "CLEAR_RECORDER rejected"
    )


def test_set_heater_and_clear_recorder_commands_and_acks(
    bridge: ConsoleBridge, link: FakeLink
) -> None:
    link.contact_station = "Svalbard"
    bridge.poll()

    # Valid SET_HEATER with duration
    bridge.handle_message(
        json.dumps({"type": "command", "cmd": "SET_HEATER", "args": ["battery", "on", "600"]})
    )
    cmd_id, arg_f64 = link.sent[-1]
    assert cmd_id == p.CMD_SET_HEATER
    assert link.sent_u64[-1] == (p.HEATER_TARGET_BATTERY << 8) | p.HEATER_MODE_ON
    assert arg_f64 == 600.0
    seq_id = bridge.console[-1].seq_id
    assert seq_id is not None
    link.acks.append(CommandAck(seq_id, p.CMD_SET_HEATER, p.ACK_OK, 600.0))
    bridge.poll()
    assert bridge.console[-1].state == "ok"
    assert bridge.console[-1].response == "Override 600 s"

    # Invalid SET_HEATER args are rejected locally without sending
    before = len(link.sent)
    bridge.handle_message(
        json.dumps({"type": "command", "cmd": "SET_HEATER", "args": ["battery", "auto", "60"]})
    )
    assert len(link.sent) == before
    assert bridge.console[-1].state == "error"

    # Sub-second duration (< 1 s) is rejected locally
    before = len(link.sent)
    bridge.handle_message(
        json.dumps({"type": "command", "cmd": "SET_HEATER", "args": ["battery", "on", "0.3"]})
    )
    assert len(link.sent) == before
    assert bridge.console[-1].state == "error"

    # CLEAR_RECORDER is refused while a download is running
    link.dumping = True
    bridge.handle_message(json.dumps({"type": "command", "cmd": "CLEAR_RECORDER", "args": []}))
    assert len(link.sent) == before
    assert bridge.console[-1].state == "error"
    link.dumping = False

    # CLEAR_RECORDER
    bridge.handle_message(json.dumps({"type": "command", "cmd": "CLEAR_RECORDER", "args": []}))
    assert link.sent[-1][0] == p.CMD_CLEAR_RECORDER
    seq_id = bridge.console[-1].seq_id
    assert seq_id is not None
    link.acks.append(CommandAck(seq_id, p.CMD_CLEAR_RECORDER, p.ACK_OK, 512.0))
    bridge.poll()
    assert bridge.console[-1].state == "ok"
    assert bridge.console[-1].response == "512 Cleared"


def test_history_bucketing_keeps_three_orbits_across_1hz_passes() -> None:
    """1 Hz live pass bursts must not evict older 30 s recorded orbits from GroundLink.history."""
    gl = object.__new__(GroundLink)
    gl._history_by_tick = {}
    # 5 hours of 30 s recorded history (600 buckets)
    for tick in range(0, 18_000, 30):
        gl._record_history(make_hk(tick))
    # Two 10-minute live passes at 1 Hz (1,200 frames)
    for tick in range(18_000, 18_600):
        gl._record_history(make_hk(tick))
    for tick in range(23_700, 24_300):
        gl._record_history(make_hk(tick))

    hist = gl.history
    assert hist[0].tick == 0  # earliest orbit was not evicted by the 1,200 live frames
    assert hist[-1].tick == 24_299
    assert len(hist) <= 1024
