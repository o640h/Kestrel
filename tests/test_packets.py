import pytest

from protocol.generated.packets import (
    ACK_OK,
    CMD_DUMP_STORED,
    ActuatorCmd,
    Command,
    CommandAck,
    Housekeeping,
    SensorTick,
    decode_any,
    decode_seq,
)


def test_actuator_cmd_matches_golden_ccsds_wire_bytes() -> None:
    """Matches the exact same hard-coded CCSDS byte vector checked in Rust."""
    cmd = ActuatorCmd(tick=0x0102030405060708, battery_heater_on=1, tank_heater_on=0)
    expected = bytes(
        [
            0x00,
            0x02,
            0xC0,
            0x2A,
            0x00,
            0x09,
            0x01,
            0x02,
            0x03,
            0x04,
            0x05,
            0x06,
            0x07,
            0x08,
            0x01,
            0x00,
        ]
    )

    assert cmd.encode(seq=42) == expected
    assert decode_seq(expected) == 42
    assert decode_seq(cmd.encode(seq=16_384)) == 0  # wraps mod 16384
    assert ActuatorCmd.decode(expected) == cmd
    assert decode_any(expected) == cmd


def test_sensor_tick_housekeeping_and_commands_round_trip() -> None:
    """SensorTick, Housekeeping, Command and CommandAck round-trip bit-for-bit over CCSDS."""
    sensor = SensorTick(
        tick=123456,
        utc_s=1.5,  # IEEE-754 BE: 3F F8 00 00 00 00 00 00
        x_m=-0.5,  # IEEE-754 BE: BF E0 00 00 00 00 00 00
        y_m=1_000.0,
        z_m=2_000.0,
        vx_m_s=-100.0,
        vy_m_s=7_500.0,
        vz_m_s=500.0,
        lat_deg=-0.5,
        lon_deg=-0.1278,
        alt_m=525300.0,
        speed_m_s=7600.0,
        sun_visible=0,
        array_power_w=0.0,
        battery_soc=0.74,
        load_power_w=112.5,
        shunted_power_w=14.25,
        bus_temp_c=18.2,
        battery_temp_c=4.1,
        panel_temp_c=-32.5,
        tank_temp_c=11.6,
    )
    raw = sensor.encode()
    assert raw[0:2] == bytes([0x10, 0x01])  # TC APID=1
    assert raw[14:16] == bytes([0x3F, 0xF8])
    assert raw[22:24] == bytes([0xBF, 0xE0])
    assert decode_any(raw) == sensor

    hk = Housekeeping(
        tick=sensor.tick,
        utc_s=sensor.utc_s,
        met_s=86400.25,
        x_m=sensor.x_m,
        y_m=sensor.y_m,
        z_m=sensor.z_m,
        vx_m_s=sensor.vx_m_s,
        vy_m_s=sensor.vy_m_s,
        vz_m_s=sensor.vz_m_s,
        lat_deg=sensor.lat_deg,
        lon_deg=sensor.lon_deg,
        alt_m=sensor.alt_m,
        speed_m_s=sensor.speed_m_s,
        period_s=5707.2,
        orbit_num=16,
        in_eclipse=1,
        array_power_w=sensor.array_power_w,
        battery_soc=sensor.battery_soc,
        load_power_w=sensor.load_power_w,
        shunted_power_w=sensor.shunted_power_w,
        bus_temp_c=sensor.bus_temp_c,
        battery_temp_c=sensor.battery_temp_c,
        panel_temp_c=sensor.panel_temp_c,
        tank_temp_c=sensor.tank_temp_c,
        battery_heater_on=1,
        tank_heater_on=0,
        battery_heater_mode=1,
        tank_heater_mode=0,
        limit_flags=0x01020304,
        event_count=2,
        recorder_frames=314,
    )
    hk_raw = hk.encode(seq=17)
    assert hk_raw[-7:-3] == bytes([0x01, 0x02, 0x03, 0x04])  # limit_flags u32 BE
    assert hk_raw[-3] == 2  # event_count u8
    assert hk_raw[-2:] == bytes([0x01, 0x3A])  # recorder_frames u16 BE (314)
    assert decode_any(hk_raw) == hk

    tc = Command(seq_id=7, cmd_id=CMD_DUMP_STORED, arg_u64=1_000, arg_f64=0.0)
    assert decode_any(tc.encode(seq=7)) == tc

    ack = CommandAck(seq_id=7, cmd_id=CMD_DUMP_STORED, status=ACK_OK, value=128.0)
    assert decode_any(ack.encode(seq=7)) == ack


def test_decode_rejects_corrupt_ccsds_packets() -> None:
    """Truncated packets and bad CCSDS version/APID headers raise ValueError."""
    raw = ActuatorCmd(tick=7, battery_heater_on=1, tank_heater_on=1).encode()

    with pytest.raises(ValueError, match="expected"):
        ActuatorCmd.decode(raw[:-1])

    bad_ver = bytes([raw[0] | 0x20]) + raw[1:]
    with pytest.raises(ValueError, match="version"):
        ActuatorCmd.decode(bad_ver)

    with pytest.raises(ValueError, match="expected"):
        SensorTick.decode(raw)
