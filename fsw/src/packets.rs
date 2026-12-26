// AUTO-GENERATED from protocol/packets.toml — do not edit by hand.

pub const CCSDS_VERSION: u16 = 0;
pub const HEADER_SIZE: usize = 6;
pub const SEQ_FLAGS_STANDALONE: u16 = 3;

pub const SEV_INFO: u8 = 0;
pub const SEV_YELLOW: u8 = 1;
pub const SEV_RED: u8 = 2;
pub const EVENT_ECLIPSE_ENTER: u16 = 1;
pub const EVENT_ECLIPSE_EXIT: u16 = 2;
pub const EVENT_BAT_HEATER_ON: u16 = 3;
pub const EVENT_BAT_HEATER_OFF: u16 = 4;
pub const EVENT_TANK_HEATER_ON: u16 = 5;
pub const EVENT_TANK_HEATER_OFF: u16 = 6;
pub const EVENT_LIMIT_YELLOW: u16 = 10;
pub const EVENT_LIMIT_RED: u16 = 11;
pub const EVENT_LIMIT_CLEARED: u16 = 12;
pub const EVENT_FSW_STARTED: u16 = 20;
pub const EVENT_FSW_RESTORED: u16 = 21;
pub const EVENT_CMD_RECEIVED: u16 = 22;
pub const EVENT_CMD_REJECTED: u16 = 23;
pub const LIMIT_BAT_SOC_YELLOW: u32 = 1;
pub const LIMIT_BAT_SOC_RED: u32 = 2;
pub const LIMIT_BAT_TEMP_YELLOW: u32 = 4;
pub const LIMIT_BAT_TEMP_RED: u32 = 8;
pub const LIMIT_BUS_TEMP_YELLOW: u32 = 16;
pub const LIMIT_BUS_TEMP_RED: u32 = 32;
pub const LIMIT_TANK_TEMP_YELLOW: u32 = 64;
pub const LIMIT_TANK_TEMP_RED: u32 = 128;
pub const CMD_PING: u16 = 1;
pub const CMD_TIME_SYNC: u16 = 2;
pub const CMD_DUMP_STORED: u16 = 3;
pub const CMD_SET_HEATER: u16 = 4;
pub const CMD_CLEAR_RECORDER: u16 = 5;
pub const HEATER_TARGET_BATTERY: u8 = 0;
pub const HEATER_TARGET_TANK: u8 = 1;
pub const HEATER_MODE_AUTO: u8 = 0;
pub const HEATER_MODE_ON: u8 = 1;
pub const HEATER_MODE_OFF: u8 = 2;
pub const ACK_OK: u8 = 0;
pub const ACK_REJECTED: u8 = 1;
pub const ACK_UNKNOWN: u8 = 2;
pub const RECORDER_CAP: u16 = 512;

fn write_bytes<const N: usize>(buf: &mut [u8], off: &mut usize, bytes: [u8; N]) {
    buf[*off..*off + N].copy_from_slice(&bytes);
    *off += N;
}

fn read_bytes<const N: usize>(buf: &[u8], off: &mut usize) -> [u8; N] {
    let mut out = [0u8; N];
    out.copy_from_slice(&buf[*off..*off + N]);
    *off += N;
    out
}

/// Extract the 14-bit CCSDS packet sequence count from the 6-byte primary header.
#[must_use]
pub fn decode_seq(data: &[u8]) -> Option<u16> {
    if data.len() < HEADER_SIZE {
        return None;
    }
    let word1 = u16::from_be_bytes([data[2], data[3]]);
    Some(word1 & 0x3FFF)
}

/// world -> fsw: hardware sensor readings for one 1-second tick
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct SensorTick {
    pub tick: u64,
    pub utc_s: f64,
    pub x_m: f64,
    pub y_m: f64,
    pub z_m: f64,
    pub vx_m_s: f64,
    pub vy_m_s: f64,
    pub vz_m_s: f64,
    pub lat_deg: f64,
    pub lon_deg: f64,
    pub alt_m: f64,
    pub speed_m_s: f64,
    pub sun_visible: u8,
    pub array_power_w: f64,
    pub battery_soc: f64,
    pub load_power_w: f64,
    pub shunted_power_w: f64,
    pub bus_temp_c: f64,
    pub battery_temp_c: f64,
    pub panel_temp_c: f64,
    pub tank_temp_c: f64,
}

impl SensorTick {
    pub const APID: u16 = 1;
    pub const PACKET_TYPE: u16 = 1;
    pub const PAYLOAD_SIZE: u16 = 161;
    pub const ENCODED_SIZE: usize = HEADER_SIZE + Self::PAYLOAD_SIZE as usize;

    #[must_use]
    pub fn encode(&self) -> [u8; Self::ENCODED_SIZE] {
        self.encode_with_seq(0)
    }

    #[must_use]
    pub fn encode_with_seq(&self, seq: u16) -> [u8; Self::ENCODED_SIZE] {
        let mut buf = [0u8; Self::ENCODED_SIZE];
        let mut off = 0;
        let word0 =
            ((CCSDS_VERSION & 0x7) << 13) | (Self::PACKET_TYPE << 12) | (Self::APID & 0x7FF);
        let word1 = (SEQ_FLAGS_STANDALONE << 14) | (seq & 0x3FFF);
        let word2 = Self::PAYLOAD_SIZE - 1;
        write_bytes(&mut buf, &mut off, word0.to_be_bytes());
        write_bytes(&mut buf, &mut off, word1.to_be_bytes());
        write_bytes(&mut buf, &mut off, word2.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.tick.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.utc_s.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.x_m.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.y_m.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.z_m.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.vx_m_s.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.vy_m_s.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.vz_m_s.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.lat_deg.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.lon_deg.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.alt_m.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.speed_m_s.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.sun_visible.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.array_power_w.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.battery_soc.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.load_power_w.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.shunted_power_w.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.bus_temp_c.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.battery_temp_c.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.panel_temp_c.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.tank_temp_c.to_be_bytes());
        buf
    }

    #[must_use]
    pub fn decode(data: &[u8]) -> Option<Self> {
        if data.len() != Self::ENCODED_SIZE {
            return None;
        }
        let mut off = 0;
        let word0 = u16::from_be_bytes(read_bytes::<2>(data, &mut off));
        let word1 = u16::from_be_bytes(read_bytes::<2>(data, &mut off));
        let word2 = u16::from_be_bytes(read_bytes::<2>(data, &mut off));
        let ver = (word0 >> 13) & 0x7;
        let ptype = (word0 >> 12) & 0x1;
        let sec_hdr = (word0 >> 11) & 0x1;
        let apid = word0 & 0x7FF;
        let seq_flags = (word1 >> 14) & 0x3;
        if ver != CCSDS_VERSION
            || ptype != Self::PACKET_TYPE
            || sec_hdr != 0
            || apid != Self::APID
            || seq_flags != SEQ_FLAGS_STANDALONE
            || word2 != Self::PAYLOAD_SIZE - 1
        {
            return None;
        }
        Some(Self {
            tick: u64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            utc_s: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            x_m: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            y_m: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            z_m: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            vx_m_s: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            vy_m_s: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            vz_m_s: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            lat_deg: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            lon_deg: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            alt_m: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            speed_m_s: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            sun_visible: u8::from_be_bytes(read_bytes::<1>(data, &mut off)),
            array_power_w: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            battery_soc: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            load_power_w: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            shunted_power_w: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            bus_temp_c: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            battery_temp_c: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            panel_temp_c: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            tank_temp_c: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
        })
    }
}

/// fsw -> world: actuator commands replying to SensorTick (lockstep)
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ActuatorCmd {
    pub tick: u64,
    pub battery_heater_on: u8,
    pub tank_heater_on: u8,
}

impl ActuatorCmd {
    pub const APID: u16 = 2;
    pub const PACKET_TYPE: u16 = 0;
    pub const PAYLOAD_SIZE: u16 = 10;
    pub const ENCODED_SIZE: usize = HEADER_SIZE + Self::PAYLOAD_SIZE as usize;

    #[must_use]
    pub fn encode(&self) -> [u8; Self::ENCODED_SIZE] {
        self.encode_with_seq(0)
    }

    #[must_use]
    pub fn encode_with_seq(&self, seq: u16) -> [u8; Self::ENCODED_SIZE] {
        let mut buf = [0u8; Self::ENCODED_SIZE];
        let mut off = 0;
        let word0 =
            ((CCSDS_VERSION & 0x7) << 13) | (Self::PACKET_TYPE << 12) | (Self::APID & 0x7FF);
        let word1 = (SEQ_FLAGS_STANDALONE << 14) | (seq & 0x3FFF);
        let word2 = Self::PAYLOAD_SIZE - 1;
        write_bytes(&mut buf, &mut off, word0.to_be_bytes());
        write_bytes(&mut buf, &mut off, word1.to_be_bytes());
        write_bytes(&mut buf, &mut off, word2.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.tick.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.battery_heater_on.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.tank_heater_on.to_be_bytes());
        buf
    }

    #[must_use]
    pub fn decode(data: &[u8]) -> Option<Self> {
        if data.len() != Self::ENCODED_SIZE {
            return None;
        }
        let mut off = 0;
        let word0 = u16::from_be_bytes(read_bytes::<2>(data, &mut off));
        let word1 = u16::from_be_bytes(read_bytes::<2>(data, &mut off));
        let word2 = u16::from_be_bytes(read_bytes::<2>(data, &mut off));
        let ver = (word0 >> 13) & 0x7;
        let ptype = (word0 >> 12) & 0x1;
        let sec_hdr = (word0 >> 11) & 0x1;
        let apid = word0 & 0x7FF;
        let seq_flags = (word1 >> 14) & 0x3;
        if ver != CCSDS_VERSION
            || ptype != Self::PACKET_TYPE
            || sec_hdr != 0
            || apid != Self::APID
            || seq_flags != SEQ_FLAGS_STANDALONE
            || word2 != Self::PAYLOAD_SIZE - 1
        {
            return None;
        }
        Some(Self {
            tick: u64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            battery_heater_on: u8::from_be_bytes(read_bytes::<1>(data, &mut off)),
            tank_heater_on: u8::from_be_bytes(read_bytes::<1>(data, &mut off)),
        })
    }
}

/// fsw -> ground: onboard housekeeping telemetry
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Housekeeping {
    pub tick: u64,
    pub utc_s: f64,
    pub met_s: f64,
    pub x_m: f64,
    pub y_m: f64,
    pub z_m: f64,
    pub vx_m_s: f64,
    pub vy_m_s: f64,
    pub vz_m_s: f64,
    pub lat_deg: f64,
    pub lon_deg: f64,
    pub alt_m: f64,
    pub speed_m_s: f64,
    pub period_s: f64,
    pub orbit_num: u32,
    pub in_eclipse: u8,
    pub array_power_w: f64,
    pub battery_soc: f64,
    pub load_power_w: f64,
    pub shunted_power_w: f64,
    pub bus_temp_c: f64,
    pub battery_temp_c: f64,
    pub panel_temp_c: f64,
    pub tank_temp_c: f64,
    pub battery_heater_on: u8,
    pub tank_heater_on: u8,
    pub battery_heater_mode: u8,
    pub tank_heater_mode: u8,
    pub limit_flags: u32,
    pub event_count: u8,
    pub recorder_frames: u16,
}

impl Housekeeping {
    pub const APID: u16 = 3;
    pub const PACKET_TYPE: u16 = 0;
    pub const PAYLOAD_SIZE: u16 = 192;
    pub const ENCODED_SIZE: usize = HEADER_SIZE + Self::PAYLOAD_SIZE as usize;

    #[must_use]
    pub fn encode(&self) -> [u8; Self::ENCODED_SIZE] {
        self.encode_with_seq(0)
    }

    #[must_use]
    pub fn encode_with_seq(&self, seq: u16) -> [u8; Self::ENCODED_SIZE] {
        let mut buf = [0u8; Self::ENCODED_SIZE];
        let mut off = 0;
        let word0 =
            ((CCSDS_VERSION & 0x7) << 13) | (Self::PACKET_TYPE << 12) | (Self::APID & 0x7FF);
        let word1 = (SEQ_FLAGS_STANDALONE << 14) | (seq & 0x3FFF);
        let word2 = Self::PAYLOAD_SIZE - 1;
        write_bytes(&mut buf, &mut off, word0.to_be_bytes());
        write_bytes(&mut buf, &mut off, word1.to_be_bytes());
        write_bytes(&mut buf, &mut off, word2.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.tick.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.utc_s.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.met_s.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.x_m.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.y_m.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.z_m.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.vx_m_s.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.vy_m_s.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.vz_m_s.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.lat_deg.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.lon_deg.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.alt_m.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.speed_m_s.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.period_s.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.orbit_num.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.in_eclipse.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.array_power_w.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.battery_soc.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.load_power_w.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.shunted_power_w.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.bus_temp_c.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.battery_temp_c.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.panel_temp_c.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.tank_temp_c.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.battery_heater_on.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.tank_heater_on.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.battery_heater_mode.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.tank_heater_mode.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.limit_flags.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.event_count.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.recorder_frames.to_be_bytes());
        buf
    }

    #[must_use]
    pub fn decode(data: &[u8]) -> Option<Self> {
        if data.len() != Self::ENCODED_SIZE {
            return None;
        }
        let mut off = 0;
        let word0 = u16::from_be_bytes(read_bytes::<2>(data, &mut off));
        let word1 = u16::from_be_bytes(read_bytes::<2>(data, &mut off));
        let word2 = u16::from_be_bytes(read_bytes::<2>(data, &mut off));
        let ver = (word0 >> 13) & 0x7;
        let ptype = (word0 >> 12) & 0x1;
        let sec_hdr = (word0 >> 11) & 0x1;
        let apid = word0 & 0x7FF;
        let seq_flags = (word1 >> 14) & 0x3;
        if ver != CCSDS_VERSION
            || ptype != Self::PACKET_TYPE
            || sec_hdr != 0
            || apid != Self::APID
            || seq_flags != SEQ_FLAGS_STANDALONE
            || word2 != Self::PAYLOAD_SIZE - 1
        {
            return None;
        }
        Some(Self {
            tick: u64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            utc_s: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            met_s: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            x_m: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            y_m: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            z_m: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            vx_m_s: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            vy_m_s: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            vz_m_s: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            lat_deg: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            lon_deg: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            alt_m: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            speed_m_s: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            period_s: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            orbit_num: u32::from_be_bytes(read_bytes::<4>(data, &mut off)),
            in_eclipse: u8::from_be_bytes(read_bytes::<1>(data, &mut off)),
            array_power_w: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            battery_soc: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            load_power_w: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            shunted_power_w: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            bus_temp_c: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            battery_temp_c: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            panel_temp_c: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            tank_temp_c: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            battery_heater_on: u8::from_be_bytes(read_bytes::<1>(data, &mut off)),
            tank_heater_on: u8::from_be_bytes(read_bytes::<1>(data, &mut off)),
            battery_heater_mode: u8::from_be_bytes(read_bytes::<1>(data, &mut off)),
            tank_heater_mode: u8::from_be_bytes(read_bytes::<1>(data, &mut off)),
            limit_flags: u32::from_be_bytes(read_bytes::<4>(data, &mut off)),
            event_count: u8::from_be_bytes(read_bytes::<1>(data, &mut off)),
            recorder_frames: u16::from_be_bytes(read_bytes::<2>(data, &mut off)),
        })
    }
}

/// fsw -> ground: onboard autonomous event (numeric ID + value, zero strings)
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Event {
    pub tick: u64,
    pub utc_s: f64,
    pub event_id: u16,
    pub severity: u8,
    pub limit: u32,
    pub value: f64,
}

impl Event {
    pub const APID: u16 = 4;
    pub const PACKET_TYPE: u16 = 0;
    pub const PAYLOAD_SIZE: u16 = 31;
    pub const ENCODED_SIZE: usize = HEADER_SIZE + Self::PAYLOAD_SIZE as usize;

    #[must_use]
    pub fn encode(&self) -> [u8; Self::ENCODED_SIZE] {
        self.encode_with_seq(0)
    }

    #[must_use]
    pub fn encode_with_seq(&self, seq: u16) -> [u8; Self::ENCODED_SIZE] {
        let mut buf = [0u8; Self::ENCODED_SIZE];
        let mut off = 0;
        let word0 =
            ((CCSDS_VERSION & 0x7) << 13) | (Self::PACKET_TYPE << 12) | (Self::APID & 0x7FF);
        let word1 = (SEQ_FLAGS_STANDALONE << 14) | (seq & 0x3FFF);
        let word2 = Self::PAYLOAD_SIZE - 1;
        write_bytes(&mut buf, &mut off, word0.to_be_bytes());
        write_bytes(&mut buf, &mut off, word1.to_be_bytes());
        write_bytes(&mut buf, &mut off, word2.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.tick.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.utc_s.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.event_id.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.severity.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.limit.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.value.to_be_bytes());
        buf
    }

    #[must_use]
    pub fn decode(data: &[u8]) -> Option<Self> {
        if data.len() != Self::ENCODED_SIZE {
            return None;
        }
        let mut off = 0;
        let word0 = u16::from_be_bytes(read_bytes::<2>(data, &mut off));
        let word1 = u16::from_be_bytes(read_bytes::<2>(data, &mut off));
        let word2 = u16::from_be_bytes(read_bytes::<2>(data, &mut off));
        let ver = (word0 >> 13) & 0x7;
        let ptype = (word0 >> 12) & 0x1;
        let sec_hdr = (word0 >> 11) & 0x1;
        let apid = word0 & 0x7FF;
        let seq_flags = (word1 >> 14) & 0x3;
        if ver != CCSDS_VERSION
            || ptype != Self::PACKET_TYPE
            || sec_hdr != 0
            || apid != Self::APID
            || seq_flags != SEQ_FLAGS_STANDALONE
            || word2 != Self::PAYLOAD_SIZE - 1
        {
            return None;
        }
        Some(Self {
            tick: u64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            utc_s: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            event_id: u16::from_be_bytes(read_bytes::<2>(data, &mut off)),
            severity: u8::from_be_bytes(read_bytes::<1>(data, &mut off)),
            limit: u32::from_be_bytes(read_bytes::<4>(data, &mut off)),
            value: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
        })
    }
}

/// ground -> fsw: telecommand uplink
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Command {
    pub seq_id: u32,
    pub cmd_id: u16,
    pub arg_u64: u64,
    pub arg_f64: f64,
}

impl Command {
    pub const APID: u16 = 5;
    pub const PACKET_TYPE: u16 = 1;
    pub const PAYLOAD_SIZE: u16 = 22;
    pub const ENCODED_SIZE: usize = HEADER_SIZE + Self::PAYLOAD_SIZE as usize;

    #[must_use]
    pub fn encode(&self) -> [u8; Self::ENCODED_SIZE] {
        self.encode_with_seq(0)
    }

    #[must_use]
    pub fn encode_with_seq(&self, seq: u16) -> [u8; Self::ENCODED_SIZE] {
        let mut buf = [0u8; Self::ENCODED_SIZE];
        let mut off = 0;
        let word0 =
            ((CCSDS_VERSION & 0x7) << 13) | (Self::PACKET_TYPE << 12) | (Self::APID & 0x7FF);
        let word1 = (SEQ_FLAGS_STANDALONE << 14) | (seq & 0x3FFF);
        let word2 = Self::PAYLOAD_SIZE - 1;
        write_bytes(&mut buf, &mut off, word0.to_be_bytes());
        write_bytes(&mut buf, &mut off, word1.to_be_bytes());
        write_bytes(&mut buf, &mut off, word2.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.seq_id.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.cmd_id.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.arg_u64.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.arg_f64.to_be_bytes());
        buf
    }

    #[must_use]
    pub fn decode(data: &[u8]) -> Option<Self> {
        if data.len() != Self::ENCODED_SIZE {
            return None;
        }
        let mut off = 0;
        let word0 = u16::from_be_bytes(read_bytes::<2>(data, &mut off));
        let word1 = u16::from_be_bytes(read_bytes::<2>(data, &mut off));
        let word2 = u16::from_be_bytes(read_bytes::<2>(data, &mut off));
        let ver = (word0 >> 13) & 0x7;
        let ptype = (word0 >> 12) & 0x1;
        let sec_hdr = (word0 >> 11) & 0x1;
        let apid = word0 & 0x7FF;
        let seq_flags = (word1 >> 14) & 0x3;
        if ver != CCSDS_VERSION
            || ptype != Self::PACKET_TYPE
            || sec_hdr != 0
            || apid != Self::APID
            || seq_flags != SEQ_FLAGS_STANDALONE
            || word2 != Self::PAYLOAD_SIZE - 1
        {
            return None;
        }
        Some(Self {
            seq_id: u32::from_be_bytes(read_bytes::<4>(data, &mut off)),
            cmd_id: u16::from_be_bytes(read_bytes::<2>(data, &mut off)),
            arg_u64: u64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            arg_f64: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
        })
    }
}

/// fsw -> ground: acknowledgement for a received telecommand
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct CommandAck {
    pub seq_id: u32,
    pub cmd_id: u16,
    pub status: u8,
    pub value: f64,
}

impl CommandAck {
    pub const APID: u16 = 6;
    pub const PACKET_TYPE: u16 = 0;
    pub const PAYLOAD_SIZE: u16 = 15;
    pub const ENCODED_SIZE: usize = HEADER_SIZE + Self::PAYLOAD_SIZE as usize;

    #[must_use]
    pub fn encode(&self) -> [u8; Self::ENCODED_SIZE] {
        self.encode_with_seq(0)
    }

    #[must_use]
    pub fn encode_with_seq(&self, seq: u16) -> [u8; Self::ENCODED_SIZE] {
        let mut buf = [0u8; Self::ENCODED_SIZE];
        let mut off = 0;
        let word0 =
            ((CCSDS_VERSION & 0x7) << 13) | (Self::PACKET_TYPE << 12) | (Self::APID & 0x7FF);
        let word1 = (SEQ_FLAGS_STANDALONE << 14) | (seq & 0x3FFF);
        let word2 = Self::PAYLOAD_SIZE - 1;
        write_bytes(&mut buf, &mut off, word0.to_be_bytes());
        write_bytes(&mut buf, &mut off, word1.to_be_bytes());
        write_bytes(&mut buf, &mut off, word2.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.seq_id.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.cmd_id.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.status.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.value.to_be_bytes());
        buf
    }

    #[must_use]
    pub fn decode(data: &[u8]) -> Option<Self> {
        if data.len() != Self::ENCODED_SIZE {
            return None;
        }
        let mut off = 0;
        let word0 = u16::from_be_bytes(read_bytes::<2>(data, &mut off));
        let word1 = u16::from_be_bytes(read_bytes::<2>(data, &mut off));
        let word2 = u16::from_be_bytes(read_bytes::<2>(data, &mut off));
        let ver = (word0 >> 13) & 0x7;
        let ptype = (word0 >> 12) & 0x1;
        let sec_hdr = (word0 >> 11) & 0x1;
        let apid = word0 & 0x7FF;
        let seq_flags = (word1 >> 14) & 0x3;
        if ver != CCSDS_VERSION
            || ptype != Self::PACKET_TYPE
            || sec_hdr != 0
            || apid != Self::APID
            || seq_flags != SEQ_FLAGS_STANDALONE
            || word2 != Self::PAYLOAD_SIZE - 1
        {
            return None;
        }
        Some(Self {
            seq_id: u32::from_be_bytes(read_bytes::<4>(data, &mut off)),
            cmd_id: u16::from_be_bytes(read_bytes::<2>(data, &mut off)),
            status: u8::from_be_bytes(read_bytes::<1>(data, &mut off)),
            value: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
        })
    }
}
