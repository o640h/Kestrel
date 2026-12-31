import subprocess
import sys
import time
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path

import pytest

from ground.link import GroundLink
from protocol.generated.packets import (
    ACK_OK,
    CMD_DUMP_STORED,
    CMD_PING,
    CMD_TIME_SYNC,
    Command,
    Event,
    SensorTick,
    decode_any,
)
from world.link import DEFAULT_FSW_BIN, FswLink
from world.sim import MissionConfig, Simulation, start_live_session


def _sample_sensor(tick: int, sun_visible: int, array_power_w: float) -> SensorTick:
    return SensorTick(
        tick=tick,
        utc_s=1_000.0 + float(tick),
        x_m=6_903_137.0,
        y_m=0.0,
        z_m=0.0,
        vx_m_s=0.0,
        vy_m_s=7_600.0,
        vz_m_s=0.0,
        lat_deg=0.0,
        lon_deg=-0.1,
        alt_m=525_000.0,
        speed_m_s=7_600.0,
        sun_visible=sun_visible,
        array_power_w=array_power_w,
        battery_soc=0.80,
        load_power_w=100.0,
        shunted_power_w=0.0,
        bus_temp_c=18.0,
        battery_temp_c=10.0,
        panel_temp_c=20.0,
        tank_temp_c=12.0,
        s_band_on=0,
        x_band_on=0,
    )


# LIVE warms up for five orbits first: 5-10 s under the sanitizers, and a test may need two starts
_LIVE_START_TIMEOUT_S = 30.0


class _DropFirstRecvSocket:
    """Proxy around a UDP socket that drops the very first received packet once."""

    def __init__(self, inner: object) -> None:
        self._inner = inner
        self.dropped = False

    def send(self, data: bytes) -> int:
        return self._inner.send(data)  # type: ignore[attr-defined]

    def recv(self, bufsize: int) -> bytes:
        data = self._inner.recv(bufsize)  # type: ignore[attr-defined]
        if not self.dropped:
            self.dropped = True
            return self._inner.recv(bufsize)  # type: ignore[attr-defined]
        return data

    def close(self) -> None:
        self._inner.close()  # type: ignore[attr-defined]


@pytest.mark.integration
def test_python_and_fsw_lockstep_round_trip() -> None:
    """Real fsw binary exchanges 10 ticks + a resent tick with Python over UDP."""
    with FswLink(epoch_s=1_000.0) as link:
        for tick in range(1, 11):
            sun_visible = 0 if tick % 2 == 0 else 1
            power = 320.0 if sun_visible else 0.0
            sensor = _sample_sensor(tick, sun_visible=sun_visible, array_power_w=power)
            hk, cmd = link.step(sensor)

            assert hk.tick == tick
            assert cmd.tick == tick
            assert link.last_hk_seq == tick - 1
            assert hk.met_s == float(tick)
            assert hk.in_eclipse == (1 - sun_visible)
            assert abs(hk.period_s - 5707.6) < 2.0

        # Resending the last tick over UDP returns the exact same reply
        last_sensor = _sample_sensor(10, sun_visible=0, array_power_w=0.0)
        hk_retry, cmd_retry = link.step(last_sensor)
        assert hk_retry.tick == 10
        assert cmd_retry.tick == 10


@pytest.mark.integration
def test_lost_housekeeping_packet_recovers_on_resend() -> None:
    """Dropping the first Housekeeping reply causes FswLink to time out, resend, and recover."""
    with FswLink(epoch_s=1_000.0, timeout_s=0.05) as link:
        proxy = _DropFirstRecvSocket(link._sock)
        link._sock = proxy  # type: ignore[assignment]

        hk, cmd = link.step(_sample_sensor(1, sun_visible=1, array_power_w=300.0))
        assert proxy.dropped
        assert hk.tick == 1
        assert cmd.tick == 1


class _DropFirstEventSocket:
    """Proxy around a UDP socket that drops the very first Event packet once."""

    def __init__(self, inner: object) -> None:
        self._inner = inner
        self.dropped = False

    def send(self, data: bytes) -> int:
        return self._inner.send(data)  # type: ignore[attr-defined]

    def recv(self, bufsize: int) -> bytes:
        while True:
            data = self._inner.recv(bufsize)  # type: ignore[attr-defined]
            if not self.dropped:
                try:
                    if isinstance(decode_any(data), Event):
                        self.dropped = True
                        continue
                except ValueError:
                    pass
            return data

    def close(self) -> None:
        self._inner.close()  # type: ignore[attr-defined]


@pytest.mark.integration
def test_lost_event_packet_recovers_on_resend() -> None:
    """Dropping an Event packet is caught by hk.event_count and recovered on resend."""
    with FswLink(epoch_s=1_000.0, timeout_s=0.05) as link:
        proxy = _DropFirstEventSocket(link._sock)
        link._sock = proxy  # type: ignore[assignment]

        cold = SensorTick(
            tick=1,
            utc_s=1_001.0,
            x_m=6_903_137.0,
            y_m=0.0,
            z_m=0.0,
            vx_m_s=0.0,
            vy_m_s=7_600.0,
            vz_m_s=0.0,
            lat_deg=0.0,
            lon_deg=0.0,
            alt_m=525_000.0,
            speed_m_s=7_600.0,
            sun_visible=0,
            array_power_w=0.0,
            battery_soc=0.80,
            load_power_w=60.0,
            shunted_power_w=0.0,
            bus_temp_c=18.0,
            battery_temp_c=2.5,
            panel_temp_c=-35.0,
            tank_temp_c=5.0,
            s_band_on=0,
            x_band_on=0,
        )
        hk, cmd = link.step(cold)
        assert proxy.dropped
        assert hk.event_count == 3  # FSW_STARTED + BAT_HEATER_ON + LIMIT_YELLOW
        assert len(link.last_events) == 3
        assert cmd.battery_heater_on == 1


@pytest.mark.integration
def test_fsw_crash_raises_runtime_error() -> None:
    """Killing fsw mid-run causes FswLink.step to raise RuntimeError with exit info."""
    with FswLink(epoch_s=1_000.0, timeout_s=0.05) as link:
        link._proc.kill()
        link._proc.wait(timeout=2.0)

        with pytest.raises(RuntimeError, match="fsw exited unexpectedly"):
            link.step(_sample_sensor(1, sun_visible=1, array_power_w=300.0))


@pytest.mark.parametrize(
    "args", [("--epoch", "nan"), ("--epoch", "inf"), ("--away-s", "nan"), ("--away-s", "-1")]
)
@pytest.mark.integration
def test_fsw_refuses_times_that_are_not_real(args: tuple[str, str]) -> None:
    result = subprocess.run(
        [DEFAULT_FSW_BIN, *args], capture_output=True, text=True, timeout=5.0, check=False
    )
    assert result.returncode == 2
    assert args[0] in result.stderr


@pytest.mark.integration
def test_fsw_exits_cleanly_after_idle_timeout() -> None:
    """If world disappears, fsw exits cleanly once its idle timeout elapses."""
    proc = subprocess.Popen(
        [str(DEFAULT_FSW_BIN), "--port", "0", "--idle-timeout", "0.15"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert proc.stdout is not None
        assert proc.stdout.readline().startswith("READY ")
        assert proc.wait(timeout=2.0) == 0
    finally:
        if proc.poll() is None:
            proc.kill()


@pytest.mark.integration
def test_simulation_steps_lockstep_with_fsw() -> None:
    """Simulation sends real orbital sensors to fsw and receives live Housekeeping."""
    cfg = MissionConfig.from_file(Path("missions/sso.toml"))
    with FswLink(epoch_s=cfg.insertion_epoch.timestamp()) as link:
        sim = Simulation(cfg, mode="scenario", fsw=link)
        hk0 = sim.sync_fsw()
        assert hk0.tick == 0
        assert hk0.met_s == 0.0

        sim.step(10)
        assert sim.last_hk is not None
        assert sim.last_cmd is not None
        assert sim.last_hk.tick == 10
        assert sim.last_cmd.tick == 10
        assert sim.last_hk.met_s == pytest.approx(10.0, abs=1e-6)
        assert abs(sim.last_hk.speed_m_s - 7_600.0) < 50.0
        assert sim.last_hk.orbit_num == 1
        assert abs(sim.last_hk.period_s - sim.period_s) < 15.0


@pytest.mark.integration
def test_cold_battery_triggers_heater_limit_and_events_over_udp() -> None:
    """Normal heater cycle (4.5 C) stays green; colder battery (2.5 C) trips yellow warning."""
    with FswLink(epoch_s=1_000.0) as link:
        cool = SensorTick(
            tick=1,
            utc_s=1_001.0,
            x_m=6_903_137.0,
            y_m=0.0,
            z_m=0.0,
            vx_m_s=0.0,
            vy_m_s=7_600.0,
            vz_m_s=0.0,
            lat_deg=0.0,
            lon_deg=0.0,
            alt_m=525_000.0,
            speed_m_s=7_600.0,
            sun_visible=0,
            array_power_w=0.0,
            battery_soc=0.80,
            load_power_w=60.0,
            shunted_power_w=0.0,
            bus_temp_c=18.0,
            battery_temp_c=4.5,
            panel_temp_c=-30.0,
            tank_temp_c=5.0,
            s_band_on=0,
            x_band_on=0,
        )
        hk1, cmd1 = link.step(cool)
        assert cmd1.battery_heater_on == 1
        assert hk1.limit_flags == 0
        assert {ev.event_id for ev in link.last_events} == {
            3,
            20,
        }  # EVENT_BAT_HEATER_ON + EVENT_FSW_STARTED

        cold = SensorTick(
            tick=2,
            utc_s=1_002.0,
            x_m=6_903_137.0,
            y_m=0.0,
            z_m=0.0,
            vx_m_s=0.0,
            vy_m_s=7_600.0,
            vz_m_s=0.0,
            lat_deg=0.0,
            lon_deg=0.0,
            alt_m=525_000.0,
            speed_m_s=7_600.0,
            sun_visible=0,
            array_power_w=0.0,
            battery_soc=0.80,
            load_power_w=75.0,
            shunted_power_w=0.0,
            bus_temp_c=41.0,
            battery_temp_c=2.5,
            panel_temp_c=-35.0,
            tank_temp_c=5.0,
            s_band_on=0,
            x_band_on=0,
        )
        hk2, cmd2 = link.step(cold)
        assert cmd2.battery_heater_on == 1
        assert hk2.limit_flags != 0
        # EVENT_LIMIT_YELLOW: two limits in one tick, each named (LIMIT_*) with its own reading
        yellow = {ev.limit: ev.value for ev in link.last_events if ev.event_id == 10}
        assert yellow == {4: 2.5, 16: 41.0}


@pytest.mark.integration
def test_live_warmup_in_eclipse_shows_discharging_battery_and_cold_panels() -> None:
    """A warmed-up LIVE start mid-eclipse has a discharging battery, cold panels, & events."""
    cfg = MissionConfig.from_file(Path("missions/sso.toml"))

    # Find a timestamp ~15 mins into eclipse so panels are cold & battery is discharging
    probe = Simulation(cfg, mode="live", start_utc=datetime(2026, 12, 25, 12, 0, 0, tzinfo=UTC))
    eclipse_s = 0
    for _ in range(int(probe.period_s)):
        probe.step(1)
        if not probe.sense(0).sun_visible:
            eclipse_s += 1
            if eclipse_s >= 900:
                break
        else:
            eclipse_s = 0
    assert eclipse_s >= 900
    target_utc = probe.utc

    sim, fsw = start_live_session(cfg, target_utc=target_utc, warmup_orbits=5)
    try:
        hk = sim.last_hk
        assert hk is not None
        assert hk.in_eclipse == 1
        assert hk.array_power_w == 0.0
        assert hk.load_power_w >= 60.0
        assert hk.battery_soc < 0.995
        assert hk.panel_temp_c < -15.0
        assert abs(hk.period_s - 5715.0) < 10.0
        assert len(sim.events) >= 2
    finally:
        fsw.close()


@pytest.mark.integration
def test_three_process_world_fsw_ground_ccsds_stream() -> None:
    """Separate world, fsw, and ground processes stream CCSDS telemetry over UDP."""
    with GroundLink(
        Path("missions/sso.toml"), mode="scenario", warp=100, radio_gated=False, save_state=False
    ) as ground:
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            ground.poll()
            if ground.last_hk is not None and ground.last_hk.tick >= 20:
                break
            time.sleep(0.05)

        hk = ground.last_hk
        assert hk is not None
        assert hk.tick >= 20
        assert ground.lost_frames == 0
        assert abs(hk.speed_m_s - 7_600.0) < 100.0
        assert (hk.x_m**2 + hk.y_m**2 + hk.z_m**2) ** 0.5 > 6_800_000.0

        # Switching mode keeps CCSDS sequence counts continuous (zero false lost frames)
        ground.set_mode("live")
        deadline = time.monotonic() + _LIVE_START_TIMEOUT_S
        while time.monotonic() < deadline:
            ground.poll()
            if ground.last_hk is not None and ground.mode == "live":
                break
            time.sleep(0.05)
        assert ground.last_hk is not None
        assert ground.mode == "live"
        assert ground.lost_frames == 0
        # No duplicate events after switching to LIVE warm-up
        ev_keys = [(ev.tick, ev.event_id, ev.limit, ev.utc_s) for ev in ground.events]
        assert len(ev_keys) == len(set(ev_keys))


@pytest.mark.integration
def test_rapid_mode_switches_land_on_the_last_one_asked_for() -> None:
    """Switches queued behind a slow LIVE start neither bounce the mode nor drop frames."""
    with GroundLink(
        Path("missions/sso.toml"), mode="scenario", warp=100, radio_gated=False, save_state=False
    ) as ground:

        def poll_for(seconds: float, *, until_frame: bool = False) -> list[str]:
            modes: list[str] = []
            deadline = time.monotonic() + seconds
            while time.monotonic() < deadline and not (until_frame and modes):
                ground.poll()
                if ground.last_hk is not None:
                    modes.append(ground.mode)
                time.sleep(0.05)
            return modes

        assert poll_for(1.0)
        ground.set_mode("live")
        poll_for(0.3)
        ground.set_mode("scenario")
        poll_for(0.3)
        ground.set_mode("live")
        assert poll_for(_LIVE_START_TIMEOUT_S, until_frame=True) == ["live"]
        assert set(poll_for(1.0)) == {"live"}  # and it stays there
        assert ground.lost_frames == 0


@pytest.mark.integration
def test_top_warp_reports_as_often_as_the_recorder() -> None:
    """At 1000x one loop covers a minute or more, which charts would draw as missing data."""
    with GroundLink(
        Path("missions/sso.toml"), mode="scenario", warp=1000, radio_gated=False, save_state=False
    ) as ground:
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            ground.poll()
            time.sleep(0.05)
        ticks = [hk.tick for hk in ground.history]
        assert ticks[-1] > 1_000
        assert max(b - a for a, b in pairwise(ticks)) <= 60
        assert ground.lost_frames == 0


@pytest.mark.integration
def test_radio_gating_blocks_outside_contact_and_dumps_at_aos() -> None:
    """Packets only flow during station passes, and AOS triggers DUMP_STORED + commands."""
    # Start scenario at launch (equator = out of contact) at 1000x warp so Svalbard AOS arrives fast
    with GroundLink(
        Path("missions/sso.toml"), mode="scenario", warp=1000, radio_gated=True
    ) as ground:
        # Wait for initial last-known snapshot (out of contact)
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            ground.poll()
            if ground.last_hk is not None:
                break
            time.sleep(0.05)
        assert ground.last_hk is not None
        assert ground.contact_station is None

        # Wait until Kestrel reaches Svalbard AOS (~20 mins sim time = ~1.2 s at 1000x)
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            ground.poll()
            if ground.contact_station is not None and ground.last_ack is not None:
                break
            time.sleep(0.05)

        assert ground.contact_station is not None
        assert ground.last_ack is not None
        assert ground.last_ack.cmd_id == CMD_DUMP_STORED
        assert ground.last_ack.status == ACK_OK
        assert len(ground.history) >= 5

        # Send PING while in contact and verify ACK_OK
        ping_seq = ground.send_command(CMD_PING)
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            ground.poll()
            if ground.last_ack is not None and ground.last_ack.seq_id == ping_seq:
                break
            time.sleep(0.05)
        assert ground.last_ack is not None
        assert ground.last_ack.seq_id == ping_seq
        assert ground.last_ack.status == ACK_OK


@pytest.mark.integration
def test_fsw_command_and_dump_stored_over_udp() -> None:
    """Direct FswLink.send_command round-trips PING, TIME_SYNC, and DUMP_STORED."""
    with FswLink(epoch_s=1_000.0) as link:
        for tick in range(61):
            link.step(_sample_sensor(tick, sun_visible=1, array_power_w=300.0))

        ack_sync, _, _ = link.send_command(
            Command(seq_id=1, cmd_id=CMD_TIME_SYNC, arg_u64=0, arg_f64=1_060.010)
        )
        assert ack_sync.status == ACK_OK
        assert abs(ack_sync.value - 10.0) < 1e-3

        ack_dump, dumped_hk, _ = link.send_command(
            Command(seq_id=2, cmd_id=CMD_DUMP_STORED, arg_u64=0, arg_f64=1_000.0)
        )
        assert ack_dump.status == ACK_OK
        assert [h.tick for h in dumped_hk] == [0, 30, 60]


@pytest.mark.integration
def test_late_reply_does_not_pass_for_the_next_page(monkeypatch: pytest.MonkeyPatch) -> None:
    """If fsw pauses, a page asked for twice arrives twice, the second time during the next one."""
    with FswLink(epoch_s=0.0, start_orbit=1) as link:
        for tick in range(0, 30 * 100, 30):
            link.step(_sample_sensor(tick, 1, 100.0))
        first = Command(seq_id=1, cmd_id=CMD_DUMP_STORED, arg_u64=1, arg_f64=0.0)
        _, page, _ = link.send_command(first)
        link._sock.send(first.encode())  # the repeat, answered after the next request goes out
        monkeypatch.setattr(link, "_drain", lambda: None)
        since = page[-1].utc_s + 1e-3
        second = Command(seq_id=2, cmd_id=CMD_DUMP_STORED, arg_u64=1, arg_f64=since)
        _, rest, _ = link.send_command(second)
        assert [hk.tick for hk in page + rest] == list(range(0, 30 * 100, 30))


@pytest.mark.integration
def test_full_512_frame_recorder_dump_transfers_every_frame() -> None:
    """Filling all 512 recorder slots and paging DUMP_STORED recovers every single frame in order."""
    with FswLink(epoch_s=1_000.0) as link:
        # 512 recorded frames at stride 30 s -> ticks 0, 30, ..., 15330
        for tick in range(0, 512 * 30, 30):
            link.step(_sample_sensor(tick, sun_visible=1, array_power_w=300.0))

        collected: list[int] = []
        since_utc = 0.0
        seq_id = 1
        while True:
            ack, page_hk, _ = link.send_command(
                Command(
                    seq_id=seq_id,
                    cmd_id=CMD_DUMP_STORED,
                    arg_u64=0 if seq_id == 1 else 1,
                    arg_f64=since_utc,
                )
            )
            assert ack.status == ACK_OK
            collected.extend(h.tick for h in page_hk)
            if len(page_hk) < 64:
                break
            since_utc = page_hk[-1].utc_s + 1e-3
            seq_id += 1

        assert len(collected) == 512
        assert collected == [i * 30 for i in range(512)]


@pytest.mark.integration
def test_ground_link_live_paged_dump_recovers_full_512_frame_history() -> None:
    """GroundLink in LIVE mode downloads all pages from the 512-frame recorder alongside live HK."""
    with GroundLink(
        Path("missions/sso.toml"), mode="live", radio_gated=False, save_state=False
    ) as ground:
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            ground.poll()
            if len(ground.history) >= 512:
                break
            time.sleep(0.05)

        hist = ground.history
        assert len(hist) >= 512
        ticks = [h.tick for h in hist]
        assert ticks == sorted(set(ticks))


@pytest.mark.integration
def test_live_start_between_passes_sends_last_real_pass_snapshot() -> None:
    """LIVE started between passes opens on the last real pass (never present-time telemetry)."""
    cfg = MissionConfig.from_file(Path("missions/sso.toml"))
    # Find a timestamp ~15 mins after a Svalbard pass ends (guaranteed out of contact)
    probe = Simulation(cfg, mode="live", start_utc=datetime(2026, 12, 26, 12, 0, 0, tzinfo=UTC))
    was_in_contact = False
    after_los_s = 0
    for _ in range(int(probe.period_s) * 2):
        probe.step(1)
        if probe.contact is not None:
            was_in_contact = True
            after_los_s = 0
        elif was_in_contact:
            after_los_s += 1
            if after_los_s >= 900:
                break
    assert after_los_s >= 900

    sim, fsw = start_live_session(cfg, target_utc=probe.utc, warmup_orbits=5)
    try:
        from world.run import collect_snapshot

        assert sim.contact is None
        assert sim.last_contact_hk is not None
        assert sim.last_hk is not None
        # Last real pass happened ~15 mins before target_utc, never at present time
        gap_s = sim.last_hk.utc_s - sim.last_contact_hk.utc_s
        assert 600.0 <= gap_s <= 1_800.0

        frames, events = collect_snapshot(sim, fsw, in_contact=False)
        cutoff = sim.last_contact_hk.utc_s
        assert len(frames) > 1
        assert all(f.utc_s <= cutoff for f in frames)
        assert all(ev.utc_s <= cutoff for ev in events)
        assert frames[-1].utc_s == cutoff
        assert frames[-1].utc_s < sim.last_hk.utc_s
    finally:
        fsw.close()


@pytest.mark.integration
def test_ground_link_reports_world_death() -> None:
    """Terminating the spawned world process cleans up fsw and makes poll raise RuntimeError."""
    with GroundLink(Path("missions/sso.toml"), mode="scenario", warp=10) as ground:
        assert ground._proc is not None
        ground._proc.terminate()
        ground._proc.wait(timeout=2.0)

        with pytest.raises(RuntimeError, match="world process exited unexpectedly"):
            ground.poll()


@pytest.mark.integration
def test_restarted_ground_commands_are_not_mistaken_for_resends() -> None:
    """Reconnecting a fresh GroundLink to a running world must not collide on command seq_id."""
    from protocol.generated.packets import (
        CMD_SET_HEATER,
        HEATER_MODE_OFF,
        HEATER_MODE_ON,
        HEATER_TARGET_BATTERY,
    )

    world_proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "world.run",
            "--mode",
            "scenario",
            "--warp",
            "1",
            "--port",
            "0",
            "--no-radio-gate",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert world_proc.stdout is not None
        ready = world_proc.stdout.readline().strip()
        assert ready.startswith("READY ")
        world_port = int(ready.split()[1])

        def send_and_wait(ground: GroundLink, mode: int, duration_s: float) -> float:
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline and ground.last_hk is None:
                ground.poll()
                time.sleep(0.02)
            seq = ground.send_command(
                CMD_SET_HEATER,
                arg_u64=(HEATER_TARGET_BATTERY << 8) | mode,
                arg_f64=duration_s,
            )
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline:
                ground.poll()
                if ground.last_ack is not None and ground.last_ack.seq_id == seq:
                    assert ground.last_ack.status == ACK_OK
                    return ground.last_ack.value
                time.sleep(0.02)
            raise AssertionError("timed out waiting for CommandAck")

        with GroundLink(Path("missions/sso.toml"), world_port=world_port) as g1:
            assert send_and_wait(g1, HEATER_MODE_ON, 600.0) == 600.0

        with GroundLink(Path("missions/sso.toml"), world_port=world_port) as g2:
            assert send_and_wait(g2, HEATER_MODE_OFF, 60.0) == 60.0
    finally:
        world_proc.terminate()
        try:
            world_proc.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            world_proc.kill()
