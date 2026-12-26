"""Lockstep UDP client & subprocess manager for Rust flight software."""

import socket
import subprocess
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

DEFAULT_FSW_BIN = Path("fsw/target/debug/kestrel-fsw")


class FswLink:
    """Manage a running 'kestrel-fsw' process & step it in lockstep over UDP."""

    def __init__(
        self,
        epoch_s: float = 0.0,
        start_orbit: int = 1,
        fsw_bin: Path = DEFAULT_FSW_BIN,
        timeout_s: float = 0.25,
        max_retries: int = 5,
    ) -> None:
        self._timeout_s = timeout_s
        self._max_retries = max_retries

        # Start Rust fsw on an ephemeral loopback port (--port 0)
        self._proc = subprocess.Popen(
            [
                str(fsw_bin),
                "--port",
                "0",
                "--epoch",
                str(epoch_s),
                "--orbit",
                str(start_orbit),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        # Wait for fsw to print "READY <port>" so we never need flaky sleep() calls
        assert self._proc.stdout is not None
        ready_line = self._proc.stdout.readline().strip()
        if not ready_line.startswith("READY "):
            err = self._proc.stderr.read() if self._proc.stderr else ""
            self.close()
            raise RuntimeError(f"fsw failed to start: {ready_line!r} {err}")

        self.port = int(ready_line.split()[1])
        self._addr = ("127.0.0.1", self.port)
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.connect(self._addr)  # accept packets only from our fsw peer
        self._sock.settimeout(timeout_s)
        self._sensor_seq = 0
        self._cmd_seq = 0
        self.last_hk_seq: int | None = None
        self.last_events: list[Event] = []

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
                if self._proc.poll() is not None:
                    err = self._proc.stderr.read() if self._proc.stderr else ""
                    raise RuntimeError(
                        f"fsw exited unexpectedly (code {self._proc.returncode}): {err}"
                    ) from None
                continue  # lost UDP packet: resend SensorTick (fsw handles retries)

        raise TimeoutError(
            f"fsw did not reply to tick {sensor.tick} after {self._max_retries} tries"
        )

    def send_command(self, cmd: Command) -> tuple[CommandAck, list[Housekeeping], list[Event]]:
        """Send a CCSDS Command to fsw & collect any dumped frames/events until CommandAck."""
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
            except TimeoutError, ConnectionRefusedError:
                if self._proc.poll() is not None:
                    err = self._proc.stderr.read() if self._proc.stderr else ""
                    raise RuntimeError(
                        f"fsw exited unexpectedly (code {self._proc.returncode}): {err}"
                    ) from None
                continue

        raise TimeoutError(
            f"fsw did not acknowledge command seq={cmd.seq_id} after {self._max_retries} tries"
        )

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
