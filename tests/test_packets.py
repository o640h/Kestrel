import pytest

from protocol.generated.packets import (
    ActuatorCmd,
    Housekeeping,
    SensorTick,
    decode_any,
)


def test_actuator_cmd_matches_golden_wire_bytes() -> None:
    """Matches the exact same hard-coded big-endian byte vector checked in Rust."""
    cmd = ActuatorCmd(tick=0x0102030405060708, battery_heater_on=1, tank_heater_on=0)
    expected = bytes(
        [0x01, 0x02, 0x00, 0x0A, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x01, 0x00]
    )

    assert cmd.encode() == expected
    assert ActuatorCmd.decode(expected) == cmd
    assert decode_any(expected) == cmd


def test_sensor_tick_and_housekeeping_round_trip() -> None:
    """SensorTick (with big-endian doubles) and Housekeeping round-trip bit-for-bit."""
    sensor = SensorTick(
        tick=123456,
        utc_s=1.5,  # IEEE-754 BE: 3F F8 00 00 00 00 00 00
        lat_deg=-0.5,  # IEEE-754 BE: BF E0 00 00 00 00 00 00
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
    assert raw[12:14] == bytes([0x3F, 0xF8])
    assert raw[20:22] == bytes([0xBF, 0xE0])
    assert decode_any(raw) == sensor

    hk = Housekeeping(
        tick=sensor.tick,
        utc_s=sensor.utc_s,
        met_s=86400.25,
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
        limit_flags=0x01020304,
    )
    hk_raw = hk.encode()
    assert hk_raw[-4:] == bytes([0x01, 0x02, 0x03, 0x04])  # u32 big-endian
    assert decode_any(hk_raw) == hk


def test_decode_rejects_corrupt_packets() -> None:
    """Truncated packets and bad version/id headers raise ValueError."""
    raw = ActuatorCmd(tick=7, battery_heater_on=1, tank_heater_on=1).encode()

    with pytest.raises(ValueError, match="expected"):
        ActuatorCmd.decode(raw[:-1])

    bad_ver = bytes([99]) + raw[1:]
    with pytest.raises(ValueError, match="version"):
        ActuatorCmd.decode(bad_ver)

    with pytest.raises(ValueError, match="expected"):
        SensorTick.decode(raw)
