"""Differential test: Rust and C++ flight software must send identical bytes for identical input.

Both binaries run side by side on one seeded stream of sensor ticks, telecommands, resends and
damaged packets. Every reply datagram and every saved state file is compared byte for byte.
"""

import math
import os
import random
import socket
import struct
import subprocess
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import pytest

from protocol.generated import packets as p

RUST_BIN = Path(os.environ.get("SHADOW_RUST_BIN", "fsw/target/debug/kestrel-fsw"))
CPP_BIN = Path(os.environ.get("SHADOW_CPP_BIN", "fsw_cpp/build/sanitize/kestrel-fsw"))

EPOCH_S = 1_000.0
TICKS = 12_000
SAVE_EVERY = 1_500
PERIOD_S = 5_707.0
ECLIPSE_S = 2_100.0
SENSOR_FIELDS = tuple(name for name in p.SensorTick.__slots__ if name != "tick")
# Quiet NaNs with either sign and a payload, infinities, negative zero, and the extremes
ODD_FLOATS = [
    struct.unpack(">d", bytes.fromhex(raw))[0]
    for raw in (
        "7ff8000000000000",
        "fff8000000000000",
        "7ff8000000001234",
        "7ff0000000000000",
        "fff0000000000000",
        "8000000000000000",
        "7fefffffffffffff",
        "0000000000000001",
    )
]
# Every limit trip and clear point and heater setpoint, by the reading it applies to
THRESHOLDS = {
    "battery_soc": [0.15, 0.17, 0.30, 0.32],
    "battery_temp_c": [0.0, 0.5, 3.0, 3.5, 5.0, 8.0, 39.5, 40.0, 44.5, 45.0],
    "bus_temp_c": [-10.0, -9.5, 0.0, 0.5, 39.5, 40.0, 49.5, 50.0],
    "tank_temp_c": [-10.0, -9.5, -7.0, -6.5, -5.0, -2.0, 44.5, 45.0, 49.5, 50.0],
}


class Fsw:
    """One flight software process and the raw datagrams it sends back."""

    def __init__(self, binary: Path, state_dir: Path | None, *args: str) -> None:
        command = [str(binary), "--port", "0", "--epoch", str(EPOCH_S), "--orbit", "7", *args]
        if state_dir is not None:
            command += ["--state-dir", str(state_dir)]
        self.proc = subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        )
        assert self.proc.stdout is not None
        ready = self.proc.stdout.readline().split()
        assert ready[:1] == ["READY"], self.proc.communicate()[1]
        self.banner = ready[2:]
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.connect(("127.0.0.1", int(ready[1])))
        self.sock.settimeout(5.0)

    def ask(self, data: bytes, last_apid: int) -> list[bytes]:
        """Send one datagram and collect the replies up to the one that ends the exchange."""
        self.sock.send(data)
        replies = [self.sock.recv(2048)]
        while int.from_bytes(replies[-1][:2]) & 0x7FF != last_apid:
            replies.append(self.sock.recv(2048))
        return replies

    def save(self) -> bytes:
        self.sock.send(b"CTRL save")
        return self.sock.recv(2048)

    def close(self) -> None:
        self.sock.close()
        self.proc.kill()
        _, err = self.proc.communicate()
        assert err == ""  # sanitizer reports and panics land here


class Pair:
    """Rust and C++ side by side. Any difference fails the test at once."""

    def __init__(self, tmp_path: Path, *args: str) -> None:
        self.dirs = (tmp_path / "rust", tmp_path / "cpp")
        self.fsws = (Fsw(RUST_BIN, self.dirs[0], *args), Fsw(CPP_BIN, self.dirs[1], *args))
        self.datagrams = 0
        self.seen: Counter[str] = Counter()

    def ask(self, data: bytes, last_apid: int) -> list[bytes]:
        rust, cpp = (fsw.ask(data, last_apid) for fsw in self.fsws)
        assert rust == cpp, f"replies differ for {data.hex()}"
        self.datagrams += len(rust)
        for raw in rust:
            pkt = p.decode_any(raw)
            self.seen[type(pkt).__name__] += 1
            if isinstance(pkt, p.Event):
                self.seen[f"event {pkt.event_id}"] += 1
            if isinstance(pkt, p.CommandAck):
                self.seen[f"cmd {pkt.cmd_id} status {pkt.status}"] += 1
            if isinstance(pkt, p.Housekeeping) and pkt.battery_heater_mode:
                self.seen["override active"] += 1
        return rust

    def ask_ignored(self, data: bytes) -> None:
        """Send something that must get no reply: an unnumbered ping right behind it does."""
        for fsw in self.fsws:
            fsw.sock.send(data)
        ping = p.Command(seq_id=0, cmd_id=p.CMD_PING, arg_u64=0, arg_f64=0.0)
        assert len(self.ask(ping.encode(), p.CommandAck.APID)) == 1
        self.seen["ignored"] += 1

    def save(self, tick: int) -> tuple[Path, Path]:
        """Save both and compare the files. Returns their paths."""
        for fsw in self.fsws:
            assert fsw.save() == f"SAVED {tick}".encode()
        name = f"fsw_state_{tick}.bin"
        for folder in self.dirs:
            assert name in os.listdir(folder)
            assert not list(folder.glob("*.tmp"))
        rust, cpp = (folder / name for folder in self.dirs)
        assert rust.read_bytes() == cpp.read_bytes()
        self.seen["saves"] += 1
        return rust, cpp

    def restart(self, rust_state: Path, cpp_state: Path, away_s: float) -> None:
        self.close()
        args = ("--away-s", str(away_s), "--state")
        self.fsws = (
            Fsw(RUST_BIN, self.dirs[0], *args, str(rust_state)),
            Fsw(CPP_BIN, self.dirs[1], *args, str(cpp_state)),
        )
        assert self.fsws[0].banner == self.fsws[1].banner

    def close(self) -> None:
        for fsw in self.fsws:
            fsw.close()


def sensor(rng: random.Random, tick: int, forced: dict[str, float]) -> p.SensorTick:
    """A rough orbit whose temperatures and charge swing through every setpoint and limit."""
    phase = 2.0 * math.pi * tick / PERIOD_S
    slow = math.sin(2.0 * math.pi * tick / 1_900.0)
    values: dict[str, float] = {
        "utc_s": EPOCH_S + tick,
        "x_m": 6.9e6 * math.cos(phase),
        "y_m": rng.gauss(0.0, 1e5),
        "z_m": 6.9e6 * math.sin(phase),
        "vx_m_s": -7_600.0 * math.sin(phase),
        "vy_m_s": rng.gauss(0.0, 10.0),
        "vz_m_s": 7_600.0 * math.cos(phase),
        "lat_deg": 82.5 * math.sin(phase),
        "lon_deg": rng.uniform(-180.0, 180.0),
        "alt_m": 525_000.0 + rng.gauss(0.0, 8_000.0),
        "speed_m_s": rng.gauss(7_600.0, 5.0),
        "array_power_w": rng.uniform(0.0, 530.0),
        "battery_soc": 0.5 + 0.45 * slow + rng.gauss(0.0, 0.01),
        "load_power_w": rng.uniform(60.0, 120.0),
        "shunted_power_w": rng.uniform(0.0, 50.0),
        "bus_temp_c": 20.0 + 34.0 * slow + rng.gauss(0.0, 0.3),
        "battery_temp_c": 10.0 + 12.0 * slow + rng.gauss(0.0, 0.3),
        "panel_temp_c": 60.0 * slow,
        "tank_temp_c": 0.0 + 12.0 * slow + rng.gauss(0.0, 0.3),
    }
    if rng.random() < 0.02:  # broken sensors, position and clock included
        for name in rng.sample(sorted(values), rng.randint(1, 4)):
            values[name] = rng.choice(ODD_FLOATS)
    values |= forced
    sun_visible = int(tick % PERIOD_S >= ECLIPSE_S)
    assert set(values) | {"sun_visible"} == set(SENSOR_FIELDS)
    return p.SensorTick(tick=tick, sun_visible=sun_visible, **values)


def threshold_edge(rng: random.Random) -> list[dict[str, float]]:
    """Two readings: far out of limits, then on a threshold or one float step either side."""
    name = rng.choice(sorted(THRESHOLDS))
    threshold = rng.choice(THRESHOLDS[name])
    beside = rng.choice(
        [threshold, math.nextafter(threshold, -1e9), math.nextafter(threshold, 1e9)]
    )
    return [{name: rng.choice([-100.0, 100.0])}, {name: beside}]


def command(rng: random.Random, seq_id: int, tick: int) -> p.Command:
    cmd_id = rng.choice([p.CMD_PING, p.CMD_TIME_SYNC, p.CMD_DUMP_STORED, p.CMD_SET_HEATER, 999])
    if rng.random() < 0.04:
        cmd_id = p.CMD_CLEAR_RECORDER
    arg_u64, arg_f64 = 0, EPOCH_S + tick + rng.uniform(-9_000.0, 60.0)
    if cmd_id == p.CMD_DUMP_STORED:
        arg_u64 = rng.choice([0, 1])
        arg_f64 = rng.choice([arg_f64, 0.0, *ODD_FLOATS])
    elif cmd_id == p.CMD_SET_HEATER:
        arg_u64 = (rng.choice([0, 1, 0, 1, 2]) << 8) | rng.choice([0, 1, 2, 1, 2, 3])
        arg_u64 |= rng.choice([0, 0, 0, 0, 0, 1 << 16, 1 << 63])
        arg_f64 = rng.choice([0.0, 0.3, 1.0, 2.5, 40.0, 300.0, 86_400.0, 86_400.5, *ODD_FLOATS])
    elif cmd_id == p.CMD_TIME_SYNC and rng.random() < 0.2:
        arg_f64 = rng.choice(ODD_FLOATS)
    return p.Command(seq_id=seq_id, cmd_id=cmd_id, arg_u64=arg_u64, arg_f64=arg_f64)


def damaged(rng: random.Random, good: bytes) -> bytes:
    """A packet that must be ignored: truncated, padded, empty, or with a broken header."""
    flipped = bytearray(good)
    flipped[rng.choice([0, 1, 4, 5])] ^= rng.choice([0x20, 0x40, 0x80])
    options = [good[: rng.randrange(len(good))], good + b"\0", b"", b"CTRL savx", bytes(flipped)]
    return rng.choice([*options, rng.randbytes(1_000)])


@pytest.fixture
def pair(tmp_path: Path) -> Iterator[Pair]:
    both = Pair(tmp_path)
    yield both
    both.close()


@pytest.mark.integration
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_rust_and_cpp_send_identical_bytes(pair: Pair, seed: int) -> None:
    rng = random.Random(seed)
    step_end, command_end = p.ActuatorCmd.APID, p.CommandAck.APID
    tick, seq_id = 0, 0
    last_command: bytes | None = None
    forced: list[dict[str, float]] = []

    for step in range(1, TICKS + 1):
        tick += 1 if rng.random() < 0.995 else rng.randint(2, 200)  # sometimes a gap
        if not forced and rng.random() < 0.1:
            forced = threshold_edge(rng)
        reading = forced.pop(0) if forced else {}
        raw = sensor(rng, tick, reading).encode(seq=step & 0x3FFF)
        first = pair.ask(raw, step_end)

        if rng.random() < 0.03:  # resent tick: the same reply, apart from the sequence counts
            again = pair.ask(raw, step_end)
            assert [r[4:] for r in again] == [r[4:] for r in first]
            pair.seen["duplicate tick"] += 1
        if rng.random() < 0.02:
            pair.ask_ignored(sensor(rng, max(0, tick - rng.randint(1, 50)), {}).encode())
        if rng.random() < 0.02:
            pair.ask_ignored(damaged(rng, raw))
        if rng.random() < 0.06:
            seq_id += 1
            last_command = command(rng, rng.choice([seq_id, seq_id, seq_id, 0]), tick).encode()
            pair.ask(last_command, command_end)
        if last_command is not None and rng.random() < 0.02:
            pair.ask(last_command, command_end)
            pair.seen["resent command"] += 1

        if step % SAVE_EVERY == 0:
            rust_state, cpp_state = pair.save(tick)
            if step % (2 * SAVE_EVERY) == 0:  # each language restarts from the other one's file
                pair.restart(cpp_state, rust_state, away_s=rng.choice([0.0, 0.5, 3_600.0]))

    pair.save(tick)
    print(f"\nseed {seed}: {pair.datagrams} datagrams compared, {dict(sorted(pair.seen.items()))}")

    # The stream has to reach every behaviour, or matching bytes would prove little
    events = {value for name, value in vars(p).items() if name.startswith("EVENT_")}
    assert {f"event {event_id}" for event_id in events} <= set(pair.seen)
    for wanted in (
        "override active",
        "duplicate tick",
        "resent command",
        "ignored",
        f"cmd {p.CMD_DUMP_STORED} status {p.ACK_OK}",
        f"cmd {p.CMD_SET_HEATER} status {p.ACK_OK}",
        f"cmd {p.CMD_SET_HEATER} status {p.ACK_REJECTED}",
        f"cmd {p.CMD_CLEAR_RECORDER} status {p.ACK_OK}",
        f"cmd 999 status {p.ACK_UNKNOWN}",
    ):
        assert pair.seen[wanted] > 0, wanted
    assert pair.seen["saves"] == TICKS // SAVE_EVERY + 1


@pytest.mark.integration
def test_fresh_starts_and_refused_saves_match(tmp_path: Path) -> None:
    broken = tmp_path / "broken.bin"
    broken.write_bytes(b"KSTFSW" + bytes(200))
    for args in ([], ["--state", str(tmp_path / "missing.bin")], ["--state", str(broken)]):
        fsws = [Fsw(binary, None, *args, "--away-s", "90") for binary in (RUST_BIN, CPP_BIN)]
        assert [fsw.banner for fsw in fsws] == [["FRESH"], ["FRESH"]]
        assert [fsw.save() for fsw in fsws] == [b"SAVE_ERR", b"SAVE_ERR"]
        raw = sensor(random.Random(0), 5, {}).encode()
        rust, cpp = (fsw.ask(raw, p.ActuatorCmd.APID) for fsw in fsws)
        assert rust == cpp
        for fsw in fsws:
            fsw.close()
