use std::fs::{self, File};
use std::io::{self, Write};
use std::path::Path;

use crate::bus::{FlightSoftware, StepOutput};
use crate::events::{EMPTY_EVENT, EVENT_LOG_CAP, EventLog, MAX_EVENTS_PER_TICK, TickEvents};
use crate::limits::LimitMonitor;
use crate::orbit::{OrbitSnapshot, OrbitTracker};
use crate::packets::{
    ActuatorCmd, CommandAck, Event, HEATER_MODE_AUTO, HEATER_MODE_OFF, HEATER_MODE_ON, Housekeeping,
};
use crate::recorder::{EMPTY_HK, RECORDER_CAP, TelemetryRecorder};
use crate::thermal::{HeaterController, HeaterMode};

const STATE_MAGIC: [u8; 6] = *b"KSTFSW";
const STATE_VERSION: u16 = 1;
/// Fixed buffer size allocated once at startup for zero-heap state saves (~115 KB used).
pub const STATE_BUF_SIZE: usize = 160 * 1024;

/// Standard IEEE 802.3 CRC32 (tableless bitwise form; ~115 KB hashes in <1 ms).
fn crc32(bytes: &[u8]) -> u32 {
    let mut crc = 0xFFFF_FFFFu32;
    for &b in bytes {
        crc ^= u32::from(b);
        for _ in 0..8 {
            let mask = (crc & 1).wrapping_neg();
            crc = (crc >> 1) ^ (0xEDB8_8320 & mask);
        }
    }
    !crc
}

struct Writer<'a> {
    buf: &'a mut [u8],
    pos: usize,
}

impl<'a> Writer<'a> {
    fn new(buf: &'a mut [u8]) -> Self {
        Self { buf, pos: 0 }
    }

    fn bytes(&mut self, data: &[u8]) -> Option<()> {
        let end = self.pos.checked_add(data.len())?;
        if end > self.buf.len() {
            return None;
        }
        self.buf[self.pos..end].copy_from_slice(data);
        self.pos = end;
        Some(())
    }

    fn u8(&mut self, v: u8) -> Option<()> {
        self.bytes(&[v])
    }

    fn u16(&mut self, v: u16) -> Option<()> {
        self.bytes(&v.to_be_bytes())
    }

    fn u32(&mut self, v: u32) -> Option<()> {
        self.bytes(&v.to_be_bytes())
    }

    fn u64(&mut self, v: u64) -> Option<()> {
        self.bytes(&v.to_be_bytes())
    }

    fn f64(&mut self, v: f64) -> Option<()> {
        self.bytes(&v.to_be_bytes())
    }

    fn opt_f64(&mut self, v: Option<f64>) -> Option<()> {
        match v {
            Some(x) => {
                self.u8(1)?;
                self.f64(x)
            }
            None => self.u8(0),
        }
    }

    fn opt_bool(&mut self, v: Option<bool>) -> Option<()> {
        match v {
            Some(b) => self.u8(if b { 2 } else { 1 }),
            None => self.u8(0),
        }
    }
}

struct Reader<'a> {
    buf: &'a [u8],
    pos: usize,
}

impl<'a> Reader<'a> {
    fn new(buf: &'a [u8]) -> Self {
        Self { buf, pos: 0 }
    }

    fn bytes(&mut self, n: usize) -> Option<&'a [u8]> {
        let end = self.pos.checked_add(n)?;
        if end > self.buf.len() {
            return None;
        }
        let slice = &self.buf[self.pos..end];
        self.pos = end;
        Some(slice)
    }

    fn u8(&mut self) -> Option<u8> {
        Some(self.bytes(1)?[0])
    }

    fn u16(&mut self) -> Option<u16> {
        Some(u16::from_be_bytes(self.bytes(2)?.try_into().ok()?))
    }

    fn u32(&mut self) -> Option<u32> {
        Some(u32::from_be_bytes(self.bytes(4)?.try_into().ok()?))
    }

    fn u64(&mut self) -> Option<u64> {
        Some(u64::from_be_bytes(self.bytes(8)?.try_into().ok()?))
    }

    fn f64(&mut self) -> Option<f64> {
        Some(f64::from_be_bytes(self.bytes(8)?.try_into().ok()?))
    }

    fn opt_f64(&mut self) -> Option<Option<f64>> {
        match self.u8()? {
            0 => Some(None),
            1 => Some(Some(self.f64()?)),
            _ => None,
        }
    }

    fn opt_bool(&mut self) -> Option<Option<bool>> {
        match self.u8()? {
            0 => Some(None),
            1 => Some(Some(false)),
            2 => Some(Some(true)),
            _ => None,
        }
    }
}

fn decode_heater_mode(raw: u8) -> Option<HeaterMode> {
    match raw {
        HEATER_MODE_AUTO => Some(HeaterMode::Auto),
        HEATER_MODE_ON => Some(HeaterMode::On),
        HEATER_MODE_OFF => Some(HeaterMode::Off),
        _ => None,
    }
}

/// Encode full FlightSoftware state into `buf` with magic header, version, and CRC32 trailer.
/// Returns the number of bytes written, or None if `buf` is too small.
pub fn encode_state(fsw: &FlightSoftware, buf: &mut [u8]) -> Option<usize> {
    let mut w = Writer::new(buf);
    w.bytes(&STATE_MAGIC)?;
    w.u16(STATE_VERSION)?;

    w.f64(fsw.epoch_s)?;
    w.u64(fsw.steps_executed)?;

    let orb = fsw.orbit.snapshot();
    w.u32(orb.orbit_num)?;
    match orb.prev_sample {
        Some((u, lat)) => {
            w.u8(1)?;
            w.f64(u)?;
            w.f64(lat)?;
        }
        None => w.u8(0)?,
    }
    w.opt_f64(orb.last_asc_node_s)?;
    w.opt_f64(orb.measured_period_s)?;

    w.opt_bool(fsw.prev_in_eclipse)?;

    let (bat_on, tank_on, bat_mode, tank_mode, bat_ticks, tank_ticks) = fsw.heaters.parts();
    w.u8(u8::from(bat_on))?;
    w.u8(u8::from(tank_on))?;
    w.u8(bat_mode as u8)?;
    w.u8(tank_mode as u8)?;
    w.u32(bat_ticks)?;
    w.u32(tank_ticks)?;

    w.u32(fsw.limits.flags())?;

    let ev_slice = fsw.event_log.as_slice();
    w.u16(u16::try_from(ev_slice.len()).ok()?)?;
    for ev in ev_slice {
        w.bytes(&ev.encode())?;
    }

    let (rec_entries, rec_len, rec_head) = fsw.recorder.parts();
    w.u16(u16::try_from(rec_len).ok()?)?;
    w.u16(u16::try_from(rec_head).ok()?)?;
    for hk in &rec_entries[..rec_len] {
        w.bytes(&hk.encode())?;
    }

    match fsw.last_reply {
        Some((tick, out)) => {
            w.u8(1)?;
            w.u64(tick)?;
            w.bytes(&out.hk.encode())?;
            w.bytes(&out.cmd.encode())?;
            w.u64(out.events.tick())?;
            w.f64(out.events.utc_s())?;
            let items = out.events.as_slice();
            w.u8(u8::try_from(items.len()).ok()?)?;
            for ev in items {
                w.bytes(&ev.encode())?;
            }
        }
        None => w.u8(0)?,
    }

    match fsw.last_cmd {
        Some((seq_id, cmd_id, ack)) => {
            w.u8(1)?;
            w.u32(seq_id)?;
            w.u16(cmd_id)?;
            w.bytes(&ack.encode())?;
        }
        None => w.u8(0)?,
    }

    let payload_len = w.pos;
    let checksum = crc32(&w.buf[..payload_len]);
    w.u32(checksum)?;
    Some(w.pos)
}

/// Decode FlightSoftware state from bytes, returning None on bad magic, version, CRC, or truncation.
pub fn decode_state(bytes: &[u8]) -> Option<FlightSoftware> {
    if bytes.len() < STATE_MAGIC.len() + 2 + 4 {
        return None;
    }
    let payload_len = bytes.len() - 4;
    let expected_crc = u32::from_be_bytes(bytes[payload_len..].try_into().ok()?);
    if crc32(&bytes[..payload_len]) != expected_crc {
        return None;
    }

    let mut r = Reader::new(&bytes[..payload_len]);
    if r.bytes(STATE_MAGIC.len())? != STATE_MAGIC {
        return None;
    }
    if r.u16()? != STATE_VERSION {
        return None;
    }

    let epoch_s = r.f64()?;
    let steps_executed = r.u64()?;

    let orbit_num = r.u32()?;
    let prev_sample = match r.u8()? {
        0 => None,
        1 => Some((r.f64()?, r.f64()?)),
        _ => return None,
    };
    let last_asc_node_s = r.opt_f64()?;
    let measured_period_s = r.opt_f64()?;
    let orbit = OrbitTracker::from_snapshot(OrbitSnapshot {
        orbit_num,
        prev_sample,
        last_asc_node_s,
        measured_period_s,
    });

    let prev_in_eclipse = r.opt_bool()?;

    let bat_on = match r.u8()? {
        0 => false,
        1 => true,
        _ => return None,
    };
    let tank_on = match r.u8()? {
        0 => false,
        1 => true,
        _ => return None,
    };
    let bat_mode = decode_heater_mode(r.u8()?)?;
    let tank_mode = decode_heater_mode(r.u8()?)?;
    let bat_ticks = r.u32()?;
    let tank_ticks = r.u32()?;
    let heaters =
        HeaterController::from_parts(bat_on, tank_on, bat_mode, tank_mode, bat_ticks, tank_ticks);

    let limits = LimitMonitor::from_flags(r.u32()?);

    let ev_len = usize::from(r.u16()?);
    if ev_len > EVENT_LOG_CAP {
        return None;
    }
    let mut ev_entries = [EMPTY_EVENT; EVENT_LOG_CAP];
    for slot in &mut ev_entries[..ev_len] {
        *slot = Event::decode(r.bytes(Event::ENCODED_SIZE)?)?;
    }
    let event_log = EventLog::from_parts(ev_entries, ev_len);

    let rec_len = usize::from(r.u16()?);
    let rec_head = usize::from(r.u16()?);
    if rec_len > RECORDER_CAP || rec_head >= RECORDER_CAP {
        return None;
    }
    let mut rec_entries = [EMPTY_HK; RECORDER_CAP];
    for slot in &mut rec_entries[..rec_len] {
        *slot = Housekeeping::decode(r.bytes(Housekeeping::ENCODED_SIZE)?)?;
    }
    let recorder = TelemetryRecorder::from_parts(rec_entries, rec_len, rec_head);

    let last_reply = match r.u8()? {
        0 => None,
        1 => {
            let tick = r.u64()?;
            let hk = Housekeeping::decode(r.bytes(Housekeeping::ENCODED_SIZE)?)?;
            let cmd = ActuatorCmd::decode(r.bytes(ActuatorCmd::ENCODED_SIZE)?)?;
            let ev_tick = r.u64()?;
            let ev_utc = r.f64()?;
            let ev_count = usize::from(r.u8()?);
            if ev_count > MAX_EVENTS_PER_TICK {
                return None;
            }
            let mut items = [EMPTY_EVENT; MAX_EVENTS_PER_TICK];
            for slot in &mut items[..ev_count] {
                *slot = Event::decode(r.bytes(Event::ENCODED_SIZE)?)?;
            }
            let events = TickEvents::from_parts(ev_tick, ev_utc, items, ev_count);
            Some((tick, StepOutput { hk, cmd, events }))
        }
        _ => return None,
    };

    let last_cmd = match r.u8()? {
        0 => None,
        1 => {
            let seq_id = r.u32()?;
            let cmd_id = r.u16()?;
            let ack = CommandAck::decode(r.bytes(CommandAck::ENCODED_SIZE)?)?;
            Some((seq_id, cmd_id, ack))
        }
        _ => return None,
    };

    if r.pos != payload_len {
        return None;
    }

    Some(FlightSoftware::from_state_parts(
        epoch_s,
        steps_executed,
        orbit,
        prev_in_eclipse,
        heaters,
        limits,
        event_log,
        recorder,
        last_reply,
        last_cmd,
    ))
}

/// Atomically save FlightSoftware state using a pre-allocated buffer (zero heap in the hot loop).
pub fn save_state_atomic(
    fsw: &FlightSoftware,
    path: &Path,
    tmp_path: &Path,
    buf: &mut [u8],
) -> io::Result<()> {
    let n = encode_state(fsw, buf).ok_or_else(|| io::Error::other("fsw state buffer too small"))?;
    let mut file = File::create(tmp_path)?;
    file.write_all(&buf[..n])?;
    file.sync_all()?;
    drop(file);
    fs::rename(tmp_path, path)
}

/// Load FlightSoftware state from disk at startup. Returns None if missing or damaged.
pub fn load_state_file(path: &Path) -> Option<FlightSoftware> {
    let bytes = fs::read(path).ok()?;
    decode_state(&bytes)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::packets::{
        CMD_SET_HEATER, Command, HEATER_MODE_OFF, HEATER_TARGET_BATTERY, SensorTick,
    };

    fn sample_sensor(tick: u64) -> SensorTick {
        SensorTick {
            tick,
            utc_s: 1_000.0 + tick as f64,
            x_m: 6_903_137.0,
            y_m: 0.0,
            z_m: 0.0,
            vx_m_s: 0.0,
            vy_m_s: 7_600.0,
            vz_m_s: 0.0,
            lat_deg: (tick as f64 * 0.06).sin() * 80.0,
            lon_deg: 0.0,
            alt_m: 525_000.0,
            speed_m_s: 7_600.0,
            sun_visible: u8::from(tick % 120 < 80),
            array_power_w: 250.0,
            battery_soc: 0.9,
            load_power_w: 60.0,
            shunted_power_w: 10.0,
            bus_temp_c: 18.0,
            battery_temp_c: 4.0,
            panel_temp_c: 20.0,
            tank_temp_c: 5.0,
        }
    }

    #[test]
    fn encode_decode_round_trip_matches_continuous_run() {
        let mut continuous = FlightSoftware::new(1_000.0, 1);
        let mut split = FlightSoftware::new(1_000.0, 1);
        let mut hk_buf = [EMPTY_HK; 4];
        let mut ev_buf = [EMPTY_EVENT; 4];

        for tick in 1..=200 {
            let s = sample_sensor(tick);
            continuous.step(s);
            split.step(s);
            if tick == 100 {
                // Active heater override at save time (50 ticks left)
                let cmd = Command {
                    seq_id: 42,
                    cmd_id: CMD_SET_HEATER,
                    arg_u64: (u64::from(HEATER_TARGET_BATTERY) << 8) | u64::from(HEATER_MODE_OFF),
                    arg_f64: 150.0,
                };
                continuous.handle_command(cmd, &mut hk_buf, &mut ev_buf);
                split.handle_command(cmd, &mut hk_buf, &mut ev_buf);
            }
        }

        let mut buf = vec![0u8; STATE_BUF_SIZE];
        let n = encode_state(&split, &mut buf).expect("encode should fit");
        let mut restored = decode_state(&buf[..n]).expect("decode should succeed");

        for tick in 201..=400 {
            let s = sample_sensor(tick);
            let a = continuous.step(s).expect("continuous");
            let b = restored.step(s).expect("restored");
            assert_eq!(a, b);
        }
        assert_eq!(continuous.recorder_len(), restored.recorder_len());
        assert_eq!(continuous.event_log_len(), restored.event_log_len());
    }

    #[test]
    fn corrupt_or_truncated_state_returns_none() {
        let mut fsw = FlightSoftware::new(1_000.0, 1);
        fsw.step(sample_sensor(1));
        let mut buf = vec![0u8; STATE_BUF_SIZE];
        let n = encode_state(&fsw, &mut buf).expect("encode");

        // Truncated
        assert!(decode_state(&buf[..n - 1]).is_none());
        // Bit flip
        buf[20] ^= 0xFF;
        assert!(decode_state(&buf[..n]).is_none());
        // Wrong version
        buf[20] ^= 0xFF;
        buf[7] = 99;
        assert!(decode_state(&buf[..n]).is_none());
    }
}
