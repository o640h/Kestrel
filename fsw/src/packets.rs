// AUTO-GENERATED from protocol/packets.toml — do not edit by hand.

pub const PROTOCOL_VERSION: u8 = 1;
pub const HEADER_SIZE: usize = 4;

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

/// world -> fsw: hardware sensor readings for one 1-second tick
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct SensorTick {
    pub tick: u64,
    pub utc_s: f64,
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
    pub const PACKET_ID: u8 = 1;
    pub const PAYLOAD_SIZE: u16 = 113;
    pub const ENCODED_SIZE: usize = HEADER_SIZE + Self::PAYLOAD_SIZE as usize;

    #[must_use]
    pub fn encode(&self) -> [u8; Self::ENCODED_SIZE] {
        let mut buf = [0u8; Self::ENCODED_SIZE];
        let mut off = 0;
        write_bytes(&mut buf, &mut off, [PROTOCOL_VERSION, Self::PACKET_ID]);
        write_bytes(&mut buf, &mut off, Self::PAYLOAD_SIZE.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.tick.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.utc_s.to_be_bytes());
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
        let [ver, id] = read_bytes::<2>(data, &mut off);
        let len = u16::from_be_bytes(read_bytes::<2>(data, &mut off));
        if ver != PROTOCOL_VERSION || id != Self::PACKET_ID || len != Self::PAYLOAD_SIZE {
            return None;
        }
        Some(Self {
            tick: u64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            utc_s: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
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
    pub const PACKET_ID: u8 = 2;
    pub const PAYLOAD_SIZE: u16 = 10;
    pub const ENCODED_SIZE: usize = HEADER_SIZE + Self::PAYLOAD_SIZE as usize;

    #[must_use]
    pub fn encode(&self) -> [u8; Self::ENCODED_SIZE] {
        let mut buf = [0u8; Self::ENCODED_SIZE];
        let mut off = 0;
        write_bytes(&mut buf, &mut off, [PROTOCOL_VERSION, Self::PACKET_ID]);
        write_bytes(&mut buf, &mut off, Self::PAYLOAD_SIZE.to_be_bytes());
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
        let [ver, id] = read_bytes::<2>(data, &mut off);
        let len = u16::from_be_bytes(read_bytes::<2>(data, &mut off));
        if ver != PROTOCOL_VERSION || id != Self::PACKET_ID || len != Self::PAYLOAD_SIZE {
            return None;
        }
        Some(Self {
            tick: u64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            battery_heater_on: u8::from_be_bytes(read_bytes::<1>(data, &mut off)),
            tank_heater_on: u8::from_be_bytes(read_bytes::<1>(data, &mut off)),
        })
    }
}

/// fsw -> ground (via world): onboard housekeeping telemetry
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Housekeeping {
    pub tick: u64,
    pub utc_s: f64,
    pub met_s: f64,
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
    pub limit_flags: u32,
}

impl Housekeeping {
    pub const PACKET_ID: u8 = 3;
    pub const PAYLOAD_SIZE: u16 = 139;
    pub const ENCODED_SIZE: usize = HEADER_SIZE + Self::PAYLOAD_SIZE as usize;

    #[must_use]
    pub fn encode(&self) -> [u8; Self::ENCODED_SIZE] {
        let mut buf = [0u8; Self::ENCODED_SIZE];
        let mut off = 0;
        write_bytes(&mut buf, &mut off, [PROTOCOL_VERSION, Self::PACKET_ID]);
        write_bytes(&mut buf, &mut off, Self::PAYLOAD_SIZE.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.tick.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.utc_s.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.met_s.to_be_bytes());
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
        write_bytes(&mut buf, &mut off, self.limit_flags.to_be_bytes());
        buf
    }

    #[must_use]
    pub fn decode(data: &[u8]) -> Option<Self> {
        if data.len() != Self::ENCODED_SIZE {
            return None;
        }
        let mut off = 0;
        let [ver, id] = read_bytes::<2>(data, &mut off);
        let len = u16::from_be_bytes(read_bytes::<2>(data, &mut off));
        if ver != PROTOCOL_VERSION || id != Self::PACKET_ID || len != Self::PAYLOAD_SIZE {
            return None;
        }
        Some(Self {
            tick: u64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            utc_s: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            met_s: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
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
            limit_flags: u32::from_be_bytes(read_bytes::<4>(data, &mut off)),
        })
    }
}

/// fsw -> ground (via world): onboard autonomous event (numeric ID + value, zero strings)
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Event {
    pub tick: u64,
    pub utc_s: f64,
    pub event_id: u16,
    pub severity: u8,
    pub value: f64,
}

impl Event {
    pub const PACKET_ID: u8 = 4;
    pub const PAYLOAD_SIZE: u16 = 27;
    pub const ENCODED_SIZE: usize = HEADER_SIZE + Self::PAYLOAD_SIZE as usize;

    #[must_use]
    pub fn encode(&self) -> [u8; Self::ENCODED_SIZE] {
        let mut buf = [0u8; Self::ENCODED_SIZE];
        let mut off = 0;
        write_bytes(&mut buf, &mut off, [PROTOCOL_VERSION, Self::PACKET_ID]);
        write_bytes(&mut buf, &mut off, Self::PAYLOAD_SIZE.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.tick.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.utc_s.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.event_id.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.severity.to_be_bytes());
        write_bytes(&mut buf, &mut off, self.value.to_be_bytes());
        buf
    }

    #[must_use]
    pub fn decode(data: &[u8]) -> Option<Self> {
        if data.len() != Self::ENCODED_SIZE {
            return None;
        }
        let mut off = 0;
        let [ver, id] = read_bytes::<2>(data, &mut off);
        let len = u16::from_be_bytes(read_bytes::<2>(data, &mut off));
        if ver != PROTOCOL_VERSION || id != Self::PACKET_ID || len != Self::PAYLOAD_SIZE {
            return None;
        }
        Some(Self {
            tick: u64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            utc_s: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
            event_id: u16::from_be_bytes(read_bytes::<2>(data, &mut off)),
            severity: u8::from_be_bytes(read_bytes::<1>(data, &mut off)),
            value: f64::from_be_bytes(read_bytes::<8>(data, &mut off)),
        })
    }
}
