"""UDP client for ground: receives CCSDS telemetry and uplinks telecommands."""

import math
import secrets
import socket
import subprocess
import sys
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Self

from protocol.generated.packets import (
    ACK_OK,
    CMD_DUMP_STORED,
    Command,
    CommandAck,
    Event,
    Housekeeping,
    decode_any,
    decode_seq,
)

type RunMode = Literal["live", "scenario"]

_HEARTBEAT_INTERVAL_S = 1.0
_HELLO_RETRY_S = 0.5
_CHILD_IDLE_TIMEOUT_S = 5.0
_DUMP_PAGE_SIZE = 64
_DUMP_RETRY_S = 2.0
# World answers every ping queued with a mode request at once, before acting on it. The old session
# still answering this much later therefore means the request never arrived.
_MODE_LOST_S = 3.0
_RX_BUFFER_BYTES = 1 << 20  # a full event log and a page of frames arrive in one burst
_HISTORY_MAX_FRAMES = 1024
_HISTORY_STRIDE_TICKS = 30  # 1024 x 30 s = ~8.5 h (> 5 orbits), immune to 1 Hz pass bursts
_SEEN_EVENTS_MAX = 1024  # far more than the onboard log can ever replay


@dataclass(slots=True)
class _DumpPage:
    """One DUMP_STORED page that has been asked for, and what has arrived of it so far."""

    seq_id: int
    since_utc: float
    hk_only: bool
    sent_mono: float
    hk: int = 0
    ev: int = 0
    max_utc: float = 0.0  # moved only by frames received, not by the time asked for
    lossy: bool = False
    events_lost: bool = False


@dataclass(frozen=True, slots=True)
class _Status:
    """World's STATUS message. Everything after the warp is optional."""

    session_id: int
    mode: RunMode
    warp: int
    station: str | None = None
    next_seqs: tuple[int, int] | None = None  # counts the next frame and event will carry
    pass_count: int | None = None


def _parse_status(raw: bytes) -> _Status | None:
    """Read a STATUS message, or return None if it is malformed."""
    parts = raw.decode("ascii", errors="ignore").split()
    if len(parts) < 4 or parts[2] not in ("live", "scenario"):
        return None
    station = parts[4] if len(parts) > 4 else "none"
    try:
        seqs = [int(n) for n in parts[5:7]]
        return _Status(
            session_id=int(parts[1]),
            mode="live" if parts[2] == "live" else "scenario",
            warp=max(1, int(parts[3])),
            station=None if station == "none" else station.replace("_", " "),
            next_seqs=(seqs[0], seqs[1]) if len(seqs) == 2 else None,
            pass_count=int(parts[7]) if len(parts) > 7 else None,
        )
    except ValueError:
        return None


class GroundLink:
    """Connects ground to a running world process (or spawns one as a separate process)."""

    def __init__(
        self,
        mission_path: Path,
        mode: RunMode = "live",
        warp: int = 1,
        world_port: int | None = None,
        radio_gated: bool = True,
        state_dir: Path | None = None,
        save_state: bool = True,
    ) -> None:
        self._proc: subprocess.Popen[str] | None = None
        if world_port is None:
            cmd = [
                sys.executable,
                "-m",
                "world.run",
                "--mission",
                str(mission_path),
                "--mode",
                mode,
                "--warp",
                str(warp),
                "--port",
                "0",
                "--idle-timeout",
                str(_CHILD_IDLE_TIMEOUT_S),
            ]
            if not radio_gated:
                cmd.append("--no-radio-gate")
            if not save_state:
                cmd.append("--no-save")
            elif state_dir is not None:
                cmd.extend(["--state-dir", str(state_dir)])
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            assert self._proc.stdout is not None
            ready = self._proc.stdout.readline().strip()
            if not ready.startswith("READY "):
                err = self._proc.stderr.read() if self._proc.stderr else ""
                self.close()
                raise RuntimeError(f"world process failed to start: {ready!r} {err}")
            self.port = int(ready.split()[1])
        else:
            self.port = world_port

        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, _RX_BUFFER_BYTES)
        self._sock.connect(("127.0.0.1", self.port))
        self._sock.setblocking(False)

        self.mode: RunMode = mode
        self.warp: int = 1 if mode == "live" else warp
        self.contact_station: str | None = None
        self.last_hk: Housekeeping | None = None
        self.last_hk_seq: int | None = None
        self._last_event_seq: int | None = None
        self.last_rx_mono: float | None = None
        self.lost_frames: int = 0
        self._history_by_tick: dict[int, Housekeeping] = {}
        self.events: deque[Event] = deque(maxlen=256)  # twice the onboard log
        self._seen_events: dict[tuple[int, int, int], None] = {}
        self._session_id: int | None = None
        self._pass_count: int | None = None  # world's count of passes, from STATUS
        self._awaiting_session: bool = False
        # The world adds one to its session id per mode request, so this is the session asked for
        self._wanted_session_id: int | None = None
        self._left_behind_mono: float | None = None  # first answer from the old session
        self._left_behind_last: float = 0.0  # and the latest one
        # Random starting seq_id so a restarted ground attaching to a live world won't
        # collide with fsw's last-command deduplication slot.
        self._next_cmd_seq_id: int = secrets.randbelow(0xFFFF_0000) + 1
        self._cmd_ccsds_seq: int = 0
        self.last_ack: CommandAck | None = None
        # Every ack in arrival order: one poll can drain several, so last_ack alone would lose some
        self.acks: deque[CommandAck] = deque(maxlen=64)
        self._last_ping = 0.0

        # Track last UTC actually downlinked in contact (not the initial stale snapshot)
        self._last_contact_utc: float = 0.0
        self._live_utc: float = 0.0  # newest live frame, before STATUS confirms nothing was lost
        self._dump: _DumpPage | None = None
        self._confirmed: bool = False  # STATUS has counted everything received so far
        self.dump_records: int = 0  # records received by the current (or last) paged dump

        self._send_ctrl("hello")
        self._last_ping = time.monotonic()

    @property
    def history(self) -> list[Housekeeping]:
        """Chronologically sorted, deduplicated Housekeeping history (for sparklines)."""
        return [self._history_by_tick[k] for k in sorted(self._history_by_tick)]

    def _record_history(self, hk: Housekeeping) -> None:
        bucket = hk.tick // _HISTORY_STRIDE_TICKS
        existing = self._history_by_tick.get(bucket)
        if existing is None or hk.tick >= existing.tick:
            self._history_by_tick[bucket] = hk
        if len(self._history_by_tick) > _HISTORY_MAX_FRAMES:
            oldest = min(self._history_by_tick)
            del self._history_by_tick[oldest]

    def _send_ctrl(self, msg: str) -> None:
        try:
            self._sock.send(f"CTRL {msg}".encode("ascii"))
        except OSError:
            pass

    def send_command(self, cmd_id: int, arg_u64: int = 0, arg_f64: float = 0.0) -> int:
        """Uplink a CCSDS Command packet to fsw (only delivered while in station contact)."""
        seq_id = self._next_cmd_seq_id
        self._next_cmd_seq_id += 1
        pkt = Command(seq_id=seq_id, cmd_id=cmd_id, arg_u64=arg_u64, arg_f64=arg_f64)
        try:
            self._sock.send(pkt.encode(seq=self._cmd_ccsds_seq))
            self._cmd_ccsds_seq = (self._cmd_ccsds_seq + 1) & 0x3FFF
        except OSError:
            pass
        return seq_id

    @property
    def dumping(self) -> bool:
        """True while a paged DUMP_STORED transfer is running."""
        return self._dump is not None

    def start_dump(self, since_utc: float = 0.0) -> bool:
        """Start a paged DUMP_STORED on operator request; False if one is already running."""
        if self.dumping:
            return False
        self.dump_records = 0
        self._request_dump_page(since_utc, hk_only=False)
        return True

    def _request_dump_page(self, since_utc: float, *, hk_only: bool) -> None:
        seq_id = self.send_command(
            CMD_DUMP_STORED,
            arg_u64=1 if hk_only else 0,
            arg_f64=since_utc,
        )
        self._dump = _DumpPage(
            seq_id=seq_id,
            since_utc=since_utc,
            hk_only=hk_only,
            sent_mono=time.monotonic(),
        )

    def _repeat_dump_page(self) -> None:
        """Ask for the same page again, with events if any went missing during it."""
        if self._dump is None:
            return
        hk_only = self._dump.hk_only and not self._dump.events_lost
        self._request_dump_page(self._dump.since_utc, hk_only=hk_only)

    def _clear_dump(self) -> None:
        self._dump = None

    def _forget_session(self) -> None:
        """Drop everything received so far: the next frames belong to another run."""
        self.last_hk = None
        self.last_hk_seq = None
        self._last_event_seq = None
        self._last_contact_utc = 0.0
        self._live_utc = 0.0
        self._clear_dump()
        self._history_by_tick.clear()
        self.events.clear()
        self._seen_events.clear()

    def set_warp(self, warp: int) -> None:
        self.warp = warp
        self._send_ctrl(f"warp {warp}")

    def set_mode(self, mode: RunMode) -> None:
        self.mode = mode
        self.warp = 1 if mode == "live" else 100
        self.contact_station = None
        self._forget_session()
        self._awaiting_session = True
        self._left_behind_mono = None
        latest = self._session_id if self._wanted_session_id is None else self._wanted_session_id
        if latest is not None:
            self._wanted_session_id = (latest + 1) & 0xFFFF_FFFF
        self._send_ctrl(f"mode {mode}")

    def _old_session_answered(self, sid: int, mode: str, now: float) -> bool:
        """Handle STATUS from a session not asked for. True if it should be used after all."""
        # After a silence world was busy or frozen, and these answers are from before it caught up
        silent = now - self._left_behind_last > 2.0 * _HEARTBEAT_INTERVAL_S
        self._left_behind_last = now
        if self._left_behind_mono is None or silent:
            self._left_behind_mono = now
        if now - self._left_behind_mono < _MODE_LOST_S:
            return False
        if mode == self.mode:
            return True  # world restarted in the right mode by itself
        self._left_behind_mono = None
        self._wanted_session_id = (sid + 1) & 0xFFFF_FFFF
        self._send_ctrl(f"mode {self.mode}")
        return False

    def _check_seq(self, last: int | None, seq: int) -> tuple[int, int]:
        """Return the newest sequence count and how many packets were missed before this one."""
        if last is None:
            return seq, 0
        missed = (seq - last - 1) & 0x3FFF
        if missed >= 0x2000:
            return last, 0  # a repeated or late packet, not thousands of lost ones
        if missed > 0 and self._dump is not None:
            self._dump.lossy = True
        return seq, missed

    def _check_next(self, last: int | None, next_seq: int) -> tuple[int, int]:
        """As `_check_seq`, given the count the next packet will have: that one is not here yet."""
        newest, missed = self._check_seq(last, next_seq)
        return ((next_seq - 1) & 0x3FFF if newest == next_seq else newest), missed

    def _count_frame(self, seq: int) -> None:
        self.last_hk_seq, missed = self._check_seq(self.last_hk_seq, seq)
        self.lost_frames += missed
        self._recover(frames=missed)

    def _recover(self, *, frames: int = 0, events: int = 0) -> None:
        """Fetch what was just lost from the recorder and event log, if Kestrel can be reached.

        The checkpoint only moves once STATUS shows nothing is missing, so it is always before the
        gap. A download already running notices the gap itself and repeats its page.
        """
        if events > 0 and self._dump is not None:
            self._dump.events_lost = True
        if frames + events > 0 and self.contact_station is not None and not self.dumping:
            self.dump_records = 0
            self._request_dump_page(self._last_contact_utc, hk_only=False)

    def _is_wanted(self, sid: int) -> bool:
        """Whether this is the session last asked for, or one started since by another client."""
        if self._wanted_session_id is None:
            return sid != self._session_id
        return (sid - self._wanted_session_id) & 0xFFFF_FFFF < 0x8000_0000

    def stale_seconds(self) -> float | None:
        """Seconds since the last Housekeeping packet arrived (None if never received)."""
        if self.last_rx_mono is None:
            return None
        return max(0.0, time.monotonic() - self.last_rx_mono)

    def _handle_status(self, raw: bytes, now: float) -> bool:
        """Follow world's session, contact and packet counts. True if the message was used."""
        status = _parse_status(raw)
        if status is None:
            return False
        if (
            self._awaiting_session
            and not self._is_wanted(status.session_id)
            and not self._old_session_answered(status.session_id, status.mode, now)
        ):
            return False  # a session already left behind

        new_session = self._session_id is not None and status.session_id != self._session_id
        # The pass count shows a new pass even if the end of the last one was missed
        same_pass = (
            self.contact_station is not None
            and not new_session
            and status.pass_count == self._pass_count
        )
        if new_session:
            self._forget_session()
        self._awaiting_session = False
        self._wanted_session_id = None
        self._session_id = status.session_id
        self._pass_count = status.pass_count
        self.mode = status.mode
        self.warp = status.warp

        if status.next_seqs is not None:
            self._check_counts(
                status.next_seqs, same_pass=same_pass, in_contact=status.station is not None
            )

        self.contact_station = status.station
        if status.station is None:
            self._clear_dump()
        elif not same_pass:
            # AOS: start paged dump from the last UTC actually downlinked in contact
            self.dump_records = 0
            self._request_dump_page(self._last_contact_utc, hk_only=False)
        return True

    def _check_counts(
        self, next_seqs: tuple[int, int], *, same_pass: bool, in_contact: bool
    ) -> None:
        """Compare world's packet counts with what arrived, and fetch anything missing."""
        self._confirmed = True
        self.last_hk_seq, missed = self._check_next(self.last_hk_seq, next_seqs[0])
        self.lost_frames += missed
        self._last_event_seq, missed_events = self._check_next(self._last_event_seq, next_seqs[1])
        if not same_pass:
            return  # the download at the start of a pass fetches everything anyway
        if missed + missed_events == 0 and not self.dumping:
            # Everything sent so far has arrived, so a later download can skip it
            self._last_contact_utc = max(self._last_contact_utc, self._live_utc)
        if in_contact:
            self._recover(frames=missed, events=missed_events)

    def _handle_hk(self, pkt: Housekeeping, seq: int, now: float) -> None:
        """Store a frame, live or downloaded, and count it towards the page being fetched."""
        self._count_frame(seq)
        self._record_history(pkt)
        if self._dump is not None and pkt.utc_s >= self._dump.since_utc:
            self._dump.hk += 1
            self._dump.max_utc = pkt.utc_s
        if self._dump is None and self.contact_station is not None and pkt.utc_s > self._live_utc:
            self._live_utc = pkt.utc_s
        # DUMP_STORED sends older frames first; never rewind last_hk backwards
        if self.last_hk is None or pkt.tick >= self.last_hk.tick:
            self.last_hk = pkt
            self.last_rx_mono = now

    def _handle_event(self, pkt: Event, seq: int) -> bool:
        """Store an event and count it towards the page. True if it had not been seen before."""
        self._last_event_seq, missed = self._check_seq(self._last_event_seq, seq)
        self._recover(events=missed)
        if self._dump is not None and pkt.utc_s >= self._dump.since_utc:
            self._dump.ev += 1
        ev_key = (pkt.num, pkt.tick, pkt.event_id)
        if ev_key in self._seen_events:
            return False
        self._seen_events[ev_key] = None
        if len(self._seen_events) > _SEEN_EVENTS_MAX:
            del self._seen_events[next(iter(self._seen_events))]
        self.events.append(pkt)
        return True

    def _handle_ack(self, pkt: CommandAck) -> None:
        """Store an ack. If it ends a page, repeat that page, ask for the next one, or finish."""
        self.last_ack = pkt
        self.acks.append(pkt)
        dump = self._dump
        if not (
            dump is not None
            and pkt.cmd_id == CMD_DUMP_STORED
            and pkt.seq_id == dump.seq_id
            and pkt.status == ACK_OK
            and math.isfinite(pkt.value)
        ):
            return
        expected_items = round(pkt.value)
        received_items = dump.hk + dump.ev
        # Live packets count too and can hide a loss, so check the sequence counts as
        # well. World sends STATUS just before this ack: without it, assume the worst.
        unconfirmed = expected_items > 0 and not self._confirmed
        short = received_items < expected_items or dump.lossy or unconfirmed
        if short and self.contact_station is not None:
            self._repeat_dump_page()
            return
        self.dump_records += expected_items
        self._last_contact_utc = max(self._last_contact_utc, dump.max_utc)
        if dump.hk >= _DUMP_PAGE_SIZE and self.contact_station:
            self._request_dump_page(dump.max_utc + 1e-3, hk_only=True)
        else:
            self._clear_dump()

    def poll(self) -> bool:
        """Drain queued CCSDS packets from world; returns True if anything arrived.

        Raises RuntimeError if a spawned world subprocess has exited unexpectedly.
        """
        if self._proc is not None and self._proc.poll() is not None:
            err = self._proc.stderr.read() if self._proc.stderr else ""
            raise RuntimeError(
                f"world process exited unexpectedly (code {self._proc.returncode}): {err}"
            )

        now = time.monotonic()
        if (
            self.last_hk is None
            and not self._awaiting_session
            and (now - self._last_ping) >= _HELLO_RETRY_S
        ):
            self._send_ctrl("hello")
            self._last_ping = now
        elif (now - self._last_ping) >= _HEARTBEAT_INTERVAL_S:
            self._send_ctrl("ping")
            self._last_ping = now

        # Retry an unanswered dump page while still in contact
        if (
            self._dump is not None
            and self.contact_station is not None
            and (now - self._dump.sent_mono) >= _DUMP_RETRY_S
        ):
            self._repeat_dump_page()

        updated = False
        while True:
            try:
                raw = self._sock.recv(1024)
            except BlockingIOError, ConnectionRefusedError:
                break
            if raw.startswith(b"STATUS "):
                updated |= self._handle_status(raw, now)
                continue
            if self._awaiting_session:
                continue  # discard in-flight packets from the previous session
            try:
                pkt = decode_any(raw)
            except ValueError:
                continue
            if isinstance(pkt, Housekeeping | Event):
                self._confirmed = False
            if isinstance(pkt, Housekeeping):
                self._handle_hk(pkt, decode_seq(raw), now)
                updated = True
            elif isinstance(pkt, Event):
                updated |= self._handle_event(pkt, decode_seq(raw))
            elif isinstance(pkt, CommandAck):
                self._handle_ack(pkt)
                updated = True
        return updated

    def close(self) -> None:
        if hasattr(self, "_sock"):
            if self._proc is not None:
                self._send_ctrl("quit")
            self._sock.close()
        if self._proc is not None and self._proc.poll() is None:
            try:
                self._proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                self._proc.terminate()
                try:
                    self._proc.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    self._proc.kill()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
