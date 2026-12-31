"""Tests for atomic LIVE save/restore, bit-for-bit continuity, Ctrl+C save, and fallback."""

import json
import os
import signal
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import pytest

from protocol.generated.packets import (
    ACK_OK,
    CMD_DUMP_STORED,
    CMD_SET_HEATER,
    EVENT_FSW_RESTORED,
    HEATER_MODE_AUTO,
    HEATER_MODE_OFF,
    HEATER_TARGET_BATTERY,
    Command,
)
from world.link import FswLink
from world.sim import MissionConfig, Simulation
from world.snapshot import (
    WORLD_STATE_FILE,
    fsw_state_filename,
    restore_live_session,
    save_live_snapshot,
)

MISSION = MissionConfig.from_file(Path("missions/sso.toml"))
START_UTC = datetime(2026, 12, 26, 12, 0, 0, tzinfo=UTC)


def _dump_all(fsw: FswLink) -> tuple[list[int], list[tuple[int, int, float]]]:
    frames: list[int] = []
    events: list[tuple[int, int, float]] = []
    since = 0.0
    seq = 1
    while True:
        ack, page_hk, page_ev = fsw.send_command(
            Command(
                seq_id=seq,
                cmd_id=CMD_DUMP_STORED,
                arg_u64=0 if seq == 1 else 1,
                arg_f64=since,
            )
        )
        assert ack.status == ACK_OK
        frames.extend(h.tick for h in page_hk)
        if seq == 1:
            events.extend((e.tick, e.event_id, e.value) for e in page_ev)
        if len(page_hk) < 64:
            break
        since = page_hk[-1].utc_s + 1e-3
        seq += 1
    return frames, events


@pytest.mark.integration
def test_save_restore_matches_continuous_2000_tick_run_exactly(tmp_path: Path) -> None:
    """1,000 ticks + save + restore + 1,000 ticks matches 2,000 continuous ticks bit-for-bit."""
    override_cmd = Command(
        seq_id=77,
        cmd_id=CMD_SET_HEATER,
        arg_u64=(HEATER_TARGET_BATTERY << 8) | HEATER_MODE_OFF,
        arg_f64=900.0,  # active across the tick-1000 save boundary, expires at tick 1400
    )

    # 1. Continuous 2,000-tick reference run
    sim_ref = Simulation(MISSION, mode="live", start_utc=START_UTC)
    with FswLink(
        epoch_s=MISSION.insertion_epoch.timestamp(), start_orbit=sim_ref.start_orbit
    ) as fsw_ref:
        sim_ref.attach_fsw(fsw_ref)
        sim_ref.step(500)
        ack, _, _ = fsw_ref.send_command(override_cmd)
        assert ack.status == ACK_OK
        sim_ref.step(1_500)
        ref_frames, ref_events = _dump_all(fsw_ref)

    # 2. Split run: 1,000 ticks -> save -> close -> restore -> 1,000 more ticks
    sim_part = Simulation(MISSION, mode="live", start_utc=START_UTC)
    with FswLink(
        epoch_s=MISSION.insertion_epoch.timestamp(),
        start_orbit=sim_part.start_orbit,
        state_dir=tmp_path,
    ) as fsw_part:
        sim_part.attach_fsw(fsw_part)
        sim_part.step(500)
        ack, _, _ = fsw_part.send_command(override_cmd)
        assert ack.status == ACK_OK
        sim_part.step(500)
        assert save_live_snapshot(sim_part, fsw_part, state_dir=tmp_path)
        saved_utc = sim_part.utc

    sim_res, fsw_res, restored = restore_live_session(
        MISSION,
        target_utc=saved_utc,
        state_dir=tmp_path,
    )
    try:
        assert restored is True
        sim_res.step(1_000)
        res_frames, res_events = _dump_all(fsw_res)

        assert sim_res.tick == sim_ref.tick == 2_000
        assert sim_res.utc == sim_ref.utc
        assert sim_res.state == sim_ref.state
        assert sim_res.power == sim_ref.power
        assert sim_res.thermal == sim_ref.thermal
        assert sim_res.last_hk == sim_ref.last_hk
        assert sim_res.last_cmd == sim_ref.last_cmd
        assert sim_res.last_contact_hk == sim_ref.last_contact_hk
        assert res_frames == ref_frames
        assert res_events == ref_events
    finally:
        fsw_res.close()


@pytest.mark.integration
def test_heater_override_expires_during_two_hour_catchup_and_logs_restored(tmp_path: Path) -> None:
    """A 20-minute heater override saved before a 2-hour break expires during catch-up."""
    sim = Simulation(MISSION, mode="live", start_utc=START_UTC)
    with FswLink(
        epoch_s=MISSION.insertion_epoch.timestamp(),
        start_orbit=sim.start_orbit,
        state_dir=tmp_path,
    ) as fsw:
        sim.attach_fsw(fsw)
        sim.step(30)
        ack, _, _ = fsw.send_command(
            Command(
                seq_id=9,
                cmd_id=CMD_SET_HEATER,
                arg_u64=(HEATER_TARGET_BATTERY << 8) | HEATER_MODE_OFF,
                arg_f64=1_200.0,  # 20 minutes
            )
        )
        assert ack.status == ACK_OK
        sim.step(1)
        assert sim.last_hk is not None
        assert sim.last_hk.battery_heater_mode == HEATER_MODE_OFF
        assert save_live_snapshot(sim, fsw, state_dir=tmp_path)
        saved_utc = sim.utc

    reopen_utc = saved_utc + timedelta(hours=2)
    sim2, fsw2, restored = restore_live_session(
        MISSION,
        target_utc=reopen_utc,
        state_dir=tmp_path,
    )
    try:
        assert restored is True
        assert sim2.utc == reopen_utc
        assert sim2.last_hk is not None
        assert sim2.last_hk.battery_heater_mode == HEATER_MODE_AUTO
        _, events = _dump_all(fsw2)
        restored_evs = [val for _, eid, val in events if eid == EVENT_FSW_RESTORED]
        assert restored_evs == [7_200.0]
    finally:
        fsw2.close()


@pytest.mark.integration
def test_ctrl_c_to_process_group_saves_live_snapshot_cleanly(tmp_path: Path) -> None:
    """Sending SIGINT (Ctrl+C) to world's process group still lets world save fsw cleanly."""
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "world.run",
            "--mode",
            "live",
            "--port",
            "0",
            "--state-dir",
            str(tmp_path),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        assert proc.stdout is not None
        ready = proc.stdout.readline().strip()
        assert ready.startswith("READY ")
        time.sleep(0.1)

        # Simulate Ctrl+C sent to the entire foreground process group
        os.killpg(os.getpgid(proc.pid), signal.SIGINT)
        assert proc.wait(timeout=5.0) == 0
    finally:
        if proc.poll() is None:
            proc.kill()

    world_file = tmp_path / WORLD_STATE_FILE
    assert world_file.is_file()
    data = json.loads(world_file.read_text(encoding="utf-8"))
    fsw_file = tmp_path / data["fsw_state_file"]
    assert fsw_file.is_file()


def test_slow_disk_gets_one_save_request(tmp_path: Path) -> None:
    """fsw runs every request it receives, so repeats would keep it too busy for the next tick."""
    with (
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as fsw,
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock,
    ):
        fsw.bind(("127.0.0.1", 0))
        fsw.settimeout(5.0)
        sock.connect(fsw.getsockname())
        sock.settimeout(0.05)
        link = FswLink.__new__(FswLink)  # no process: this test plays the part of fsw
        link._sock = sock
        link._proc = Mock(poll=lambda: None)
        link.state_dir = tmp_path

        with ThreadPoolExecutor(1) as pool:
            saved = pool.submit(link.save_state)
            request, addr = fsw.recvfrom(64)
            assert request == b"CTRL save"
            time.sleep(0.5)  # ten receive timeouts long
            fsw.sendto(b"SAVED 42", addr)
            assert saved.result(timeout=5.0) == 42
        fsw.setblocking(False)
        with pytest.raises(BlockingIOError):
            fsw.recv(64)


@pytest.mark.integration
def test_stopping_during_a_live_start_leaves_no_fsw_behind(tmp_path: Path) -> None:
    args = ["--mode", "live", "--port", "0", "--state-dir", str(tmp_path)]
    proc = subprocess.Popen([sys.executable, "-m", "world.run", *args], stdout=subprocess.PIPE)
    children = Path(f"/proc/{proc.pid}/task/{proc.pid}/children")
    try:
        deadline = time.monotonic() + 5.0
        while not (fsw_pids := children.read_text().split()):
            assert time.monotonic() < deadline
            time.sleep(0.01)
        time.sleep(0.3)  # well into the warm-up
        proc.send_signal(signal.SIGTERM)
        assert proc.wait(timeout=3.0) == 0
        assert not any(Path(f"/proc/{pid}").exists() for pid in fsw_pids)
    finally:
        if proc.poll() is None:
            proc.kill()


@pytest.mark.integration
def test_autosave_survives_world_being_killed(tmp_path: Path) -> None:
    """A crash or power cut loses minutes, not the session."""
    code = "import world.run as r; r.AUTOSAVE_INTERVAL_S = 0.5; r.main()"
    args = ["--mode", "live", "--port", "0", "--state-dir", str(tmp_path)]
    proc = subprocess.Popen([sys.executable, "-c", code, *args], stdout=subprocess.PIPE, text=True)
    fsw_pids: list[int] = []
    try:
        assert proc.stdout is not None
        assert proc.stdout.readline().startswith("READY ")
        children = Path(f"/proc/{proc.pid}/task/{proc.pid}/children").read_text()
        fsw_pids = [int(pid) for pid in children.split()]
        deadline = time.monotonic() + 10.0
        while not (tmp_path / WORLD_STATE_FILE).is_file():
            assert time.monotonic() < deadline
            time.sleep(0.05)
    finally:
        proc.kill()  # SIGKILL: no chance to save on the way out
        proc.wait(timeout=5.0)
        for pid in fsw_pids:
            os.kill(pid, signal.SIGTERM)

    config = MissionConfig.from_file(Path("missions/sso.toml"))
    _, fsw, restored = restore_live_session(config, state_dir=tmp_path)
    fsw.close()
    assert restored


@pytest.mark.integration
def test_damaged_overflow_and_mission_change_fall_back_to_fresh_start(tmp_path: Path) -> None:
    """Corrupt JSON, huge utc_s, truncated fsw binary, or edited mission never crash."""
    # 1. Corrupt live_state.json
    (tmp_path / WORLD_STATE_FILE).write_text("{not valid json", encoding="utf-8")
    sim, fsw, restored = restore_live_session(
        MISSION, target_utc=START_UTC, state_dir=tmp_path, warmup_orbits=1
    )
    try:
        assert restored is False
        assert sim.last_hk is not None
    finally:
        fsw.close()

    # 2. Save a valid snapshot
    sim_good = Simulation(MISSION, mode="live", start_utc=START_UTC)
    with FswLink(
        epoch_s=MISSION.insertion_epoch.timestamp(),
        start_orbit=sim_good.start_orbit,
        state_dir=tmp_path,
    ) as fsw_good:
        sim_good.attach_fsw(fsw_good)
        sim_good.step(60)
        assert save_live_snapshot(sim_good, fsw_good, state_dir=tmp_path)
        saved_utc = sim_good.utc

    # 3. Mission altitude edited (525 km -> 400 km) must start fresh instead of restoring 525 km
    edited_mission = replace(MISSION, altitude_m=400_000.0)
    sim_ed, fsw_ed, restored_ed = restore_live_session(
        edited_mission,
        target_utc=saved_utc + timedelta(seconds=10),
        state_dir=tmp_path,
        warmup_orbits=1,
    )
    try:
        assert restored_ed is False
        assert sim_ed.last_hk is not None
        assert sim_ed.last_hk.alt_m < 450_000.0
    finally:
        fsw_ed.close()

    # 4. Huge utc_s (OverflowError in datetime.fromtimestamp) must fall back cleanly
    world_data = json.loads((tmp_path / WORLD_STATE_FILE).read_text(encoding="utf-8"))
    bad_utc = dict(world_data, utc_s=1e20)
    (tmp_path / WORLD_STATE_FILE).write_text(json.dumps(bad_utc), encoding="utf-8")
    sim_ov, fsw_ov, restored_ov = restore_live_session(
        MISSION, target_utc=START_UTC, state_dir=tmp_path, warmup_orbits=1
    )
    try:
        assert restored_ov is False
        assert sim_ov.last_hk is not None
    finally:
        fsw_ov.close()

    # Restore valid JSON, then truncate fsw_state_<tick>.bin -> must fall back cleanly
    (tmp_path / WORLD_STATE_FILE).write_text(json.dumps(world_data), encoding="utf-8")
    fsw_path = tmp_path / fsw_state_filename(60)
    raw = fsw_path.read_bytes()
    fsw_path.write_bytes(raw[:-5])
    sim_tr, fsw_tr, restored_tr = restore_live_session(
        MISSION,
        target_utc=saved_utc + timedelta(seconds=10),
        state_dir=tmp_path,
        warmup_orbits=1,
    )
    try:
        assert restored_tr is False
        assert sim_tr.last_hk is not None
    finally:
        fsw_tr.close()


@pytest.mark.integration
def test_crash_between_fsw_and_world_save_keeps_previous_good_pair(tmp_path: Path) -> None:
    """Tick-versioned fsw saves mean an interrupted second save never destroys the first."""
    sim = Simulation(MISSION, mode="live", start_utc=START_UTC)
    with FswLink(
        epoch_s=MISSION.insertion_epoch.timestamp(),
        start_orbit=sim.start_orbit,
        state_dir=tmp_path,
    ) as fsw:
        sim.attach_fsw(fsw)
        sim.step(60)
        assert save_live_snapshot(sim, fsw, state_dir=tmp_path)
        saved_utc = sim.utc
        assert (tmp_path / fsw_state_filename(60)).is_file()

        # Simulate a crash right after fsw saves tick 120, before live_state.json is written
        sim.step(60)
        assert fsw.save_state() == 120
        assert (tmp_path / fsw_state_filename(120)).is_file()
        assert (tmp_path / fsw_state_filename(60)).is_file()

    # Reloading must still cleanly restore the intact tick-60 pair!
    sim2, fsw2, restored = restore_live_session(
        MISSION,
        target_utc=saved_utc + timedelta(seconds=5),
        state_dir=tmp_path,
    )
    try:
        assert restored is True
        assert sim2.tick == 65
        # Saving again cleans up the older/orphaned fsw_state_*.bin files
        assert save_live_snapshot(sim2, fsw2, state_dir=tmp_path)
        bins = sorted(p.name for p in tmp_path.glob("fsw_state_*.bin"))
        assert bins == [fsw_state_filename(65)]
    finally:
        fsw2.close()
