"""Standalone world process: runs Simulation + fsw and streams CCSDS packets to ground."""

import argparse
import math
import signal
import socket
import sys
import time
from collections import deque
from datetime import UTC, datetime
from pathlib import Path

from protocol.generated.packets import CMD_DUMP_STORED, Command, Event, Housekeeping, decode_any
from world.link import FswLink
from world.sim import MissionConfig, RunMode, Simulation, start_live_session
from world.snapshot import DEFAULT_STATE_DIR, restore_live_session, save_live_snapshot

DEFAULT_MISSION = Path("missions/sso.toml")
TICK_LOOP_HZ = 20.0
_REPORT_TICKS = 30  # the recorder's own spacing, so charts look the same at any warp
_MAX_REPORTS = 64  # per loop, so catching up after a long sleep never overflows UDP buffers
AUTOSAVE_INTERVAL_S = 300.0  # the most a crash or power cut can lose of a LIVE session
_CLOCK_SET_BACK_S = 60.0  # LIVE cannot run backwards, so past this it starts again
_SNAPSHOT_BATCH_SIZE = 64  # paced 64 frames per 50 ms tick so UDP buffers never overflow


def _start_session(
    config: MissionConfig,
    mode: RunMode,
    state_dir: Path | None = DEFAULT_STATE_DIR,
) -> tuple[Simulation, FswLink]:
    if mode == "live":
        if state_dir is not None:
            sim, fsw, _ = restore_live_session(config, state_dir=state_dir)
            return sim, fsw
        return start_live_session(config)
    sim = Simulation(config, mode="scenario")
    fsw = FswLink(
        epoch_s=config.insertion_epoch.timestamp(),
        start_orbit=sim.start_orbit,
    )
    sim.attach_fsw(fsw)
    return sim, fsw


def collect_snapshot(
    sim: Simulation,
    fsw: FswLink,
    in_contact: bool,
) -> tuple[list[Housekeeping], list[Event]]:
    """Select the initial telemetry frames and events to send on ground hello."""
    if in_contact:
        frames = [sim.last_hk] if sim.last_hk is not None else []
        return frames, list(sim.events)

    # Out of contact: send telemetry from the last real pass (not present-time data),
    # so LOS counts genuinely from that pass and charts start with full pre-pass history.
    if sim.last_contact_hk is not None:
        cutoff_utc = sim.last_contact_hk.utc_s
        frames: list[Housekeeping] = []
        events: list[Event] = []
        # Pull all recorded pages up to the last pass (up to full 512-frame recorder)
        try:
            since = 0.0
            for page_idx in range(10):
                _, page, evs = fsw.send_command(
                    Command(
                        seq_id=page_idx + 1,  # so a late reply cannot pass for the next page
                        cmd_id=CMD_DUMP_STORED,
                        arg_u64=0 if page_idx == 0 else 1,
                        arg_f64=since,
                    )
                )
                if page_idx == 0:
                    events.extend(ev for ev in evs if ev.utc_s <= cutoff_utc)
                frames.extend(hk_item for hk_item in page if hk_item.utc_s <= cutoff_utc)
                if len(page) < 64 or page[-1].utc_s >= cutoff_utc:
                    break
                since = page[-1].utc_s + 1e-3
        except TimeoutError:
            pass
        frames.append(sim.last_contact_hk)
        return frames, events

    if sim.last_hk is not None:
        # Fresh SCENARIO launch before any pass has occurred yet
        return [sim.last_hk], []
    return [], []


def run_world(
    config: MissionConfig,
    mode: RunMode = "live",
    warp: int = 1,
    port: int = 9002,
    idle_timeout_s: float = 0.0,
    radio_gated: bool = True,
    state_dir: Path | None = DEFAULT_STATE_DIR,
) -> None:
    """Run world + fsw and serve CCSDS telemetry over loopback UDP to ground.

    When radio_gated is True, live telemetry and telecommands only cross between fsw
    and ground while Kestrel is in S-band contact with a ground station.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", port))
    sock.setblocking(False)
    bound_port = sock.getsockname()[1]

    stop = False
    starting = False

    def _handle_signal(_signum: int, _frame: object) -> None:
        nonlocal stop
        stop = True
        if starting:
            raise SystemExit(0)  # a LIVE start takes seconds, and there is nothing to save yet

    def _start() -> tuple[Simulation, FswLink]:
        nonlocal starting
        starting = True
        try:
            return _start_session(config, mode, state_dir=state_dir)
        finally:
            starting = False

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    sim, fsw = _start()
    print(f"READY {bound_port}", flush=True)

    ground_addr: tuple[str, int] | None = None
    last_ground_seen = time.monotonic()
    session_id = int(time.time_ns() & 0xFFFF_FFFF)
    seq_hk = 0
    seq_ev = 0
    seq_ack = 0
    step_accum = 0.0
    last_loop = time.monotonic()
    pass_count = 0
    last_save = time.monotonic()
    snapshot_queue: deque[Housekeeping] = deque()

    def _save_live() -> None:
        nonlocal last_save
        last_save = time.monotonic()
        if mode == "live" and state_dir is not None:
            try:
                save_live_snapshot(sim, fsw, state_dir)
            except OSError:
                pass  # an unwritable folder must not stop the simulation

    def _contact_token() -> str:
        if not radio_gated:
            return sim.contact.station.replace(" ", "_") if sim.contact else "Direct"
        return sim.contact.station.replace(" ", "_") if sim.contact else "none"

    def _in_contact() -> bool:
        return (not radio_gated) or (sim.contact is not None)

    def _send_packet(raw: bytes) -> None:
        if ground_addr is None:
            return
        try:
            sock.sendto(raw, ground_addr)
        except OSError:
            pass

    def _send_status() -> None:
        # The next sequence counts let ground notice when the last packets sent were lost,
        # and the pass count when it missed the end of one pass and the start of the next
        token = _contact_token()
        text = f"STATUS {session_id} {mode} {warp} {token} {seq_hk} {seq_ev} {pass_count}"
        _send_packet(text.encode("ascii"))

    def _send_snapshot() -> None:
        nonlocal seq_hk, seq_ev
        snapshot_queue.clear()
        _send_status()
        frames, events = collect_snapshot(sim, fsw, _in_contact())
        if frames:
            # Send the newest frame immediately so ground populates on the first poll,
            # then trickle older recorded history in 64-frame batches to avoid UDP drops.
            _send_packet(frames[-1].encode(seq=seq_hk))
            seq_hk = (seq_hk + 1) & 0x3FFF
            snapshot_queue.extend(frames[:-1])
        for ev in events:
            _send_packet(ev.encode(seq=seq_ev))
            seq_ev = (seq_ev + 1) & 0x3FFF

    prev_contact_token = _contact_token()

    try:
        while not stop:
            now_mono = time.monotonic()
            next_mode: RunMode | None = None
            mode_requests = 0

            # 1. Drain control messages and CCSDS telecommands from ground
            while True:
                try:
                    raw, addr = sock.recvfrom(1024)
                except BlockingIOError:
                    break
                last_ground_seen = now_mono
                if raw.startswith(b"CTRL "):
                    parts = raw.decode("ascii", errors="ignore").split()
                    cmd = parts[1] if len(parts) > 1 else ""
                    if cmd == "hello":
                        ground_addr = addr
                        _send_snapshot()
                    elif cmd == "ping":
                        ground_addr = addr
                        _send_status()
                    elif cmd == "warp" and len(parts) > 2:
                        try:
                            warp = max(1, int(parts[2]))
                            _send_status()
                        except ValueError:
                            pass
                    elif cmd == "mode" and len(parts) > 2 and parts[2] in ("live", "scenario"):
                        # Starting LIVE takes seconds, so only the last of several queued requests
                        # is run. Each still counts, so ground knows which session is its own.
                        next_mode = "live" if parts[2] == "live" else "scenario"
                        warp = 1 if next_mode == "live" else 100
                        mode_requests += 1
                    elif cmd == "quit":
                        stop = True
                        break
                    continue

                # CCSDS telecommand uplink: only reaches fsw while in ground-station contact
                if not _in_contact():
                    continue
                try:
                    pkt = decode_any(raw)
                except ValueError:
                    continue
                if isinstance(pkt, Command):
                    ground_addr = addr
                    try:
                        ack, dumped_hk, dumped_ev = fsw.send_command(pkt)
                    except TimeoutError:
                        continue  # don't crash world if a single command times out
                    for hk_item in dumped_hk:
                        _send_packet(hk_item.encode(seq=seq_hk))
                        seq_hk = (seq_hk + 1) & 0x3FFF
                    for ev_item in dumped_ev:
                        _send_packet(ev_item.encode(seq=seq_ev))
                        seq_ev = (seq_ev + 1) & 0x3FFF
                    if dumped_hk or dumped_ev:
                        _send_status()  # ahead of the ack, so ground can check the whole page
                    _send_packet(ack.encode(seq=seq_ack))
                    seq_ack = (seq_ack + 1) & 0x3FFF

            if stop:
                break
            if idle_timeout_s > 0.0 and (now_mono - last_ground_seen) > idle_timeout_s:
                break

            ahead_s = (sim.utc - datetime.now(UTC)).total_seconds() if mode == "live" else 0.0
            if next_mode is None and ahead_s > _CLOCK_SET_BACK_S:
                next_mode = "live"
                mode_requests = 1

            if next_mode is not None:
                _save_live()
                mode = next_mode
                session_id = (session_id + mode_requests) & 0xFFFF_FFFF
                fsw.close()
                sim, fsw = _start()
                prev_contact_token = _contact_token()
                step_accum = 0.0
                last_save = time.monotonic()
                _send_snapshot()

            # 1b. Trickle any queued snapshot history in safe 64-frame batches
            for _ in range(min(_SNAPSHOT_BATCH_SIZE, len(snapshot_queue))):
                hk_item = snapshot_queue.popleft()
                _send_packet(hk_item.encode(seq=seq_hk))
                seq_hk = (seq_hk + 1) & 0x3FFF

            # 2. Advance simulation on fixed 1 s ticks
            elapsed_wall = min(0.5, now_mono - last_loop)
            last_loop = now_mono

            if mode == "live":
                steps = max(0, int((datetime.now(UTC) - sim.utc).total_seconds()))
            else:
                step_accum += warp * elapsed_wall
                steps = int(step_accum)
                step_accum -= steps

            report_ticks = max(_REPORT_TICKS, math.ceil(steps / _MAX_REPORTS))
            while steps > 0:
                prev_tick = sim.tick
                sim.step(min(steps, report_ticks))
                steps -= sim.tick - prev_tick
                cur_token = _contact_token()
                if cur_token != prev_contact_token:
                    if prev_contact_token == "none":
                        pass_count += 1
                    prev_contact_token = cur_token
                    _send_status()
                if _in_contact():
                    for ev in sim.events:
                        if ev.tick > prev_tick:
                            _send_packet(ev.encode(seq=seq_ev))
                            seq_ev = (seq_ev + 1) & 0x3FFF
                    if sim.last_hk is not None:
                        _send_packet(sim.last_hk.encode(seq=seq_hk))
                        seq_hk = (seq_hk + 1) & 0x3FFF

            # 3. Save now and then, so a crash loses minutes rather than the whole session
            if time.monotonic() - last_save >= AUTOSAVE_INTERVAL_S:
                _save_live()

            time.sleep(1.0 / TICK_LOOP_HZ)
    finally:
        try:
            _save_live()
        finally:
            fsw.close()
            sock.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Kestrel world simulation process")
    parser.add_argument("--mode", choices=("live", "scenario"), default="live")
    parser.add_argument("--warp", type=int, default=1)
    parser.add_argument("--port", type=int, default=9002)
    parser.add_argument(
        "--idle-timeout",
        type=float,
        default=0.0,
        help="Exit after N seconds without ground heartbeat (0 = disabled)",
    )
    parser.add_argument(
        "--no-radio-gate",
        action="store_true",
        help="Disable pass contact gating (stream telemetry continuously)",
    )
    parser.add_argument("--mission", type=Path, default=DEFAULT_MISSION)
    parser.add_argument(
        "--state-dir",
        type=Path,
        default=DEFAULT_STATE_DIR,
        help="Directory for LIVE save/restore snapshots",
    )
    parser.add_argument(
        "--no-save",
        action="store_true",
        help="Disable LIVE snapshot load and save",
    )
    args = parser.parse_args()

    config = MissionConfig.from_file(args.mission)
    run_world(
        config,
        mode=args.mode,
        warp=args.warp,
        port=args.port,
        idle_timeout_s=args.idle_timeout,
        radio_gated=not args.no_radio_gate,
        state_dir=None if args.no_save else args.state_dir,
    )


if __name__ == "__main__":
    main()
    sys.exit(0)
