"""Lockstep UDP client & subprocess manager for the C++ flight software."""

import os
import select
import socket
import subprocess
import time
from pathlib import Path
from typing import Self

from protocol.generated.packets import (
    CMD_DUMP_STORED,
    ActuatorCmd,
    Command,
    CommandAck,
    Event,
    Housekeeping,
    SensorTick,
    decode_any,
    decode_seq,
)

_SAVE_TIMEOUT_S = 10.0  # a busy disk can hold up fsw's fsync for seconds
_RX_BUFFER_BYTES = 1 << 20  # a full event log and a page of frames arrive in one burst

# KESTREL_FSW_BIN picks another build, such as the ASan + UBSan one
DEFAULT_FSW_BIN = Path(os.environ.get("KESTREL_FSW_BIN", "fsw/build/debug/kestrel-fsw"))


class FswLink:
    """Manage a running 'kestrel-fsw' process & step it in lockstep over UDP."""

    def __init__(
        self,
        epoch_s: float = 0.0,
        start_orbit: int = 1,
        fsw_bin: Path = DEFAULT_FSW_BIN,
        timeout_s: float = 0.25,
        max_retries: int = 5,
        state_path: Path | None = None,
        state_dir: Path | None = None,
        away_s: float = 0.0,
    ) -> None:
        self._max_retries = max_retries
        self.state_dir = state_dir

        cmd = [
            str(fsw_bin),
            "--port",
            "0",
            "--epoch",
            str(epoch_s),
            "--orbit",
            str(start_orbit),
        ]
        if state_path is not None:
            cmd.extend(["--state", str(state_path)])
        if state_dir is not None:
            cmd.extend(["--state-dir", str(state_dir)])
        if away_s > 0.0:
            cmd.extend(["--away-s", str(away_s)])

        # Own session so Ctrl+C (SIGINT to the foreground group) lets world save fsw first
        self._proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )

        # Wait for fsw to print "READY <port> [RESTORED <tick> | FRESH]"
        assert self._proc.stdout is not None
        ready_line = self._proc.stdout.readline().strip()
        if not ready_line.startswith("READY "):
            err = self._proc.stderr.read() if self._proc.stderr else ""
            self.close()
            raise RuntimeError(f"fsw failed to start: {ready_line!r} {err}")

        parts = ready_line.split()
        self.port = int(parts[1])
        self.restored_tick: int | None = (
            int(parts[3]) if len(parts) >= 4 and parts[2] == "RESTORED" else None
        )
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, _RX_BUFFER_BYTES)
        self._sock.connect(("127.0.0.1", self.port))  # accept packets only from our fsw peer
        self._sock.settimeout(timeout_s)
        self._sensor_seq = 0
        self._cmd_seq = 0
        self.last_hk_seq: int | None = None
        self.last_events: list[Event] = []

    def _check_running(self) -> None:
        """Raise RuntimeError with fsw's own error output if it has exited."""
        if self._proc.poll() is not None:
            err = self._proc.stderr.read() if self._proc.stderr else ""
            raise RuntimeError(f"fsw exited unexpectedly (code {self._proc.returncode}): {err}")

    def step(self, sensor: SensorTick) -> tuple[Housekeeping, ActuatorCmd]:
        """Send SensorTick & wait for matching Housekeeping, Events, + ActuatorCmd."""
        payload = sensor.encode(seq=self._sensor_seq)
        self._sensor_seq = (self._sensor_seq + 1) & 0x3FFF

        for _ in range(self._max_retries):
            hk: Housekeeping | None = None
            hk_seq: int | None = None
            events: list[Event] = []
            self._sock.send(payload)
            try:
                while True:
                    raw = self._sock.recv(512)
                    try:
                        pkt = decode_any(raw)
                    except ValueError:
                        continue  # ignore stray or corrupt packets
                    if isinstance(pkt, Housekeeping) and pkt.tick == sensor.tick:
                        hk = pkt
                        hk_seq = decode_seq(raw)
                    elif isinstance(pkt, Event) and pkt.tick == sensor.tick:
                        events.append(pkt)
                    elif (
                        isinstance(pkt, ActuatorCmd)
                        and pkt.tick == sensor.tick
                        and hk is not None
                        and len(events) == hk.event_count
                    ):
                        self.last_hk_seq = hk_seq
                        self.last_events = events
                        return (hk, pkt)
            except TimeoutError, ConnectionRefusedError:
                self._check_running()
                continue  # lost UDP packet: resend SensorTick (fsw handles retries)

        raise TimeoutError(
            f"fsw did not reply to tick {sensor.tick} after {self._max_retries} tries"
        )

    def send_command(self, cmd: Command) -> tuple[CommandAck, list[Housekeeping], list[Event]]:
        """Send a CCSDS Command to fsw & collect any dumped frames/events until CommandAck."""
        self._drain()
        payload = cmd.encode(seq=self._cmd_seq)
        self._cmd_seq = (self._cmd_seq + 1) & 0x3FFF

        for _ in range(self._max_retries):
            dumped_hk: list[Housekeeping] = []
            dumped_ev: list[Event] = []
            self._sock.send(payload)
            try:
                while True:
                    raw = self._sock.recv(512)
                    try:
                        pkt = decode_any(raw)
                    except ValueError:
                        continue
                    if isinstance(pkt, Housekeeping):
                        dumped_hk.append(pkt)
                    elif isinstance(pkt, Event):
                        dumped_ev.append(pkt)
                    elif isinstance(pkt, CommandAck) and pkt.seq_id == cmd.seq_id:
                        if cmd.cmd_id == CMD_DUMP_STORED:
                            expected = round(pkt.value)
                            if len(dumped_hk) + len(dumped_ev) != expected:
                                break  # incomplete UDP dump page: retry cleanly
                        return (pkt, dumped_hk, dumped_ev)
                    elif isinstance(pkt, CommandAck):
                        # The end of a late reply to an earlier command: none of it was ours
                        dumped_hk.clear()
                        dumped_ev.clear()
            except TimeoutError, ConnectionRefusedError:
                self._check_running()
                continue

        raise TimeoutError(
            f"fsw did not acknowledge command seq={cmd.seq_id} after {self._max_retries} tries"
        )

    def _drain(self) -> None:
        """Throw away late replies to earlier resends, which would be mistaken for the next one."""
        while select.select([self._sock], [], [], 0.0)[0]:
            self._sock.recv(512)

    def save_state(self) -> int | None:
        """Ask fsw to atomically save its current state; returns the saved tick or None.

        The request is sent once: fsw runs every copy it gets, so repeating it to a slow disk
        would queue up more saves and leave fsw too busy for the next tick.
        """
        if self.state_dir is None or self._proc.poll() is not None:
            return None
        deadline = time.monotonic() + _SAVE_TIMEOUT_S
        try:
            self._drain()
            self._sock.send(b"CTRL save")
            while time.monotonic() < deadline and self._proc.poll() is None:
                try:
                    raw = self._sock.recv(512)
                except TimeoutError:
                    continue
                if raw.startswith(b"SAVED "):
                    return int(raw.split()[1])
                if raw == b"SAVE_ERR":
                    return None
        except OSError, ValueError, IndexError:
            pass
        return None

    def close(self) -> None:
        if hasattr(self, "_sock"):
            self._sock.close()
        if self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                self._proc.kill()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
