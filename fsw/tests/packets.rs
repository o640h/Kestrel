use kestrel_fsw::packets::{
    ACK_OK, ActuatorCmd, CMD_DUMP_STORED, Command, CommandAck, SensorTick, decode_seq,
};

#[test]
fn actuator_cmd_matches_golden_ccsds_wire_bytes() {
    let cmd = ActuatorCmd {
        tick: 0x0102_0304_0506_0708,
        battery_heater_on: 1,
        tank_heater_on: 0,
    };

    // Identical golden byte vector asserted in tests/test_packets.py:
    // CCSDS primary header (6 bytes):
    //   word0 = 0x0002 (ver=0, type=0 TM, sec=0, apid=2)
    //   word1 = 0xC02A (seq_flags=0b11 standalone, seq=42)
    //   word2 = 0x0009 (payload_size - 1 = 10 - 1 = 9)
    // payload (10 bytes): tick (u64 BE) + bat=1 + tank=0
    let expected: [u8; 16] = [
        0x00, 0x02, 0xC0, 0x2A, 0x00, 0x09, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x01,
        0x00,
    ];

    assert_eq!(cmd.encode_with_seq(42), expected);
    assert_eq!(decode_seq(&expected), Some(42));
    assert_eq!(ActuatorCmd::decode(&expected), Some(cmd));
}

#[test]
fn sensor_tick_and_commands_round_trip_big_endian_ccsds() {
    let pkt = SensorTick {
        tick: 123_456,
        utc_s: 1.5, // IEEE-754 BE: 3F F8 00 00 00 00 00 00
        x_m: -0.5,  // IEEE-754 BE: BF E0 00 00 00 00 00 00
        y_m: 1_000.0,
        z_m: 2_000.0,
        vx_m_s: -100.0,
        vy_m_s: 7_500.0,
        vz_m_s: 500.0,
        lat_deg: -0.5,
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
    // word0 for TC APID=1: (1 << 12) | 1 = 0x1001
    assert_eq!(&bytes[0..2], &[0x10, 0x01]);
    // 6-byte header + 8-byte tick = offset 14 for utc_s, offset 22 for x_m
    assert_eq!(&bytes[14..16], &[0x3F, 0xF8]);
    assert_eq!(&bytes[22..24], &[0xBF, 0xE0]);
    assert_eq!(SensorTick::decode(&bytes), Some(pkt));

    let tc = Command {
        seq_id: 7,
        cmd_id: CMD_DUMP_STORED,
        arg_u64: 1_000,
        arg_f64: 0.0,
    };
    let tc_bytes = tc.encode_with_seq(7);
    assert_eq!(&tc_bytes[0..2], &[0x10, 0x05]); // TC APID=5
    assert_eq!(Command::decode(&tc_bytes), Some(tc));

    let ack = CommandAck {
        seq_id: 7,
        cmd_id: CMD_DUMP_STORED,
        status: ACK_OK,
        value: 128.0,
    };
    assert_eq!(CommandAck::decode(&ack.encode()), Some(ack));
}

#[test]
fn decode_rejects_truncated_wrong_version_and_wrong_apid() {
    let cmd = ActuatorCmd {
        tick: 7,
        battery_heater_on: 1,
        tank_heater_on: 1,
    };
    let bytes = cmd.encode();

    assert_eq!(ActuatorCmd::decode(&bytes[..5]), None);

    let mut bad_ver = bytes;
    bad_ver[0] |= 0x20; // set CCSDS version bits to 1 (invalid)
    assert_eq!(ActuatorCmd::decode(&bad_ver), None);

    // 0xFFFF length field must return None without overflowing u16
    let mut bad_len = bytes;
    bad_len[4] = 0xFF;
    bad_len[5] = 0xFF;
    assert_eq!(ActuatorCmd::decode(&bad_len), None);

    assert_eq!(SensorTick::decode(&bytes), None);
    assert_eq!(decode_seq(&bytes[..3]), None);
}
