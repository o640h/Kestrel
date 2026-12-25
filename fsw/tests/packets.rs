use kestrel_fsw::packets::{ActuatorCmd, SensorTick};

#[test]
fn actuator_cmd_matches_golden_wire_bytes() {
    let cmd = ActuatorCmd {
        tick: 0x0102_0304_0506_0708,
        battery_heater_on: 1,
        tank_heater_on: 0,
    };

    // Identical golden byte vector asserted in tests/test_packets.py:
    // header (v=1, id=2, len=10) + tick (u64 big-endian) + bat=1 + tank=0
    let expected: [u8; 14] = [
        0x01, 0x02, 0x00, 0x0A, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x01, 0x00,
    ];

    assert_eq!(cmd.encode(), expected);
    assert_eq!(ActuatorCmd::decode(&expected), Some(cmd));
}

#[test]
fn sensor_tick_encodes_ieee754_big_endian_and_round_trips_all_fields() {
    let pkt = SensorTick {
        tick: 123_456,
        utc_s: 1.5,    // IEEE-754 BE: 3F F8 00 00 00 00 00 00
        lat_deg: -0.5, // IEEE-754 BE: BF E0 00 00 00 00 00 00
        lon_deg: -0.1278,
        alt_m: 525_300.0,
        speed_m_s: 7_600.0,
        sun_visible: 0,
        array_power_w: 0.0,
        battery_soc: 0.74,
        load_power_w: 112.5,
        shunted_power_w: 0.0,
        bus_temp_c: 18.2,
        battery_temp_c: 4.1,
        panel_temp_c: -32.5,
        tank_temp_c: 11.6,
    };

    let bytes = pkt.encode();
    assert_eq!(bytes.len(), SensorTick::ENCODED_SIZE);
    assert_eq!(&bytes[12..14], &[0x3F, 0xF8]);
    assert_eq!(&bytes[20..22], &[0xBF, 0xE0]);
    assert_eq!(SensorTick::decode(&bytes), Some(pkt));
}

#[test]
fn decode_rejects_truncated_wrong_version_and_wrong_id() {
    let cmd = ActuatorCmd {
        tick: 7,
        battery_heater_on: 1,
        tank_heater_on: 1,
    };
    let bytes = cmd.encode();

    assert_eq!(ActuatorCmd::decode(&bytes[..5]), None);

    let mut bad_ver = bytes;
    bad_ver[0] = 99;
    assert_eq!(ActuatorCmd::decode(&bad_ver), None);

    assert_eq!(SensorTick::decode(&bytes), None);
}
