use crate::packets::Housekeeping;

/// Store one Housekeeping frame every 30 s (~4.2 hours / 2.6 orbits in 512 slots, zero heap).
pub const RECORD_STRIDE_TICKS: u64 = 30;
pub const RECORDER_CAP: usize = crate::packets::RECORDER_CAP as usize;
/// Max Housekeeping frames sent per DUMP_STORED page so UDP socket buffers never overflow.
pub const DUMP_PAGE_SIZE: usize = 64;

pub const EMPTY_HK: Housekeeping = Housekeeping {
    tick: 0,
    utc_s: 0.0,
    met_s: 0.0,
    x_m: 0.0,
    y_m: 0.0,
    z_m: 0.0,
    vx_m_s: 0.0,
    vy_m_s: 0.0,
    vz_m_s: 0.0,
    lat_deg: 0.0,
    lon_deg: 0.0,
    alt_m: 0.0,
    speed_m_s: 0.0,
    period_s: 0.0,
    orbit_num: 0,
    in_eclipse: 0,
    array_power_w: 0.0,
    battery_soc: 0.0,
    load_power_w: 0.0,
    shunted_power_w: 0.0,
    bus_temp_c: 0.0,
    battery_temp_c: 0.0,
    panel_temp_c: 0.0,
    tank_temp_c: 0.0,
    battery_heater_on: 0,
    tank_heater_on: 0,
    battery_heater_mode: 0,
    tank_heater_mode: 0,
    limit_flags: 0,
    event_count: 0,
    recorder_frames: 0,
};

/// Fixed-size onboard telemetry recorder ring buffer (zero heap allocation).
pub struct TelemetryRecorder {
    entries: [Housekeeping; RECORDER_CAP],
    len: usize,
    head: usize,
}

impl Default for TelemetryRecorder {
    fn default() -> Self {
        Self::new()
    }
}

impl TelemetryRecorder {
    #[must_use]
    pub const fn new() -> Self {
        Self {
            entries: [EMPTY_HK; RECORDER_CAP],
            len: 0,
            head: 0,
        }
    }

    /// Record a Housekeeping frame if its tick falls on the recording stride.
    pub fn record(&mut self, hk: Housekeeping) {
        if !hk.tick.is_multiple_of(RECORD_STRIDE_TICKS) {
            return;
        }
        self.entries[self.head] = hk;
        self.head = (self.head + 1) % RECORDER_CAP;
        if self.len < RECORDER_CAP {
            self.len += 1;
        }
    }

    #[must_use]
    pub const fn len(&self) -> usize {
        self.len
    }

    /// Number of stored frames after `record()` runs for `tick`.
    #[must_use]
    pub const fn len_after(&self, tick: u64) -> usize {
        if tick.is_multiple_of(RECORD_STRIDE_TICKS) && self.len < RECORDER_CAP {
            self.len + 1
        } else {
            self.len
        }
    }

    #[must_use]
    pub const fn is_empty(&self) -> bool {
        self.len == 0
    }

    /// Clear all recorded frames (used by CMD_CLEAR_RECORDER).
    pub fn clear(&mut self) {
        self.len = 0;
        self.head = 0;
    }

    /// Copy stored frames with 'utc_s >= since_utc_s' in chronological order into 'out'.
    pub fn copy_since(&self, since_utc_s: f64, out: &mut [Housekeeping]) -> usize {
        let start = if self.len == RECORDER_CAP {
            self.head
        } else {
            0
        };
        let mut written = 0;
        for i in 0..self.len {
            if written >= out.len() {
                break;
            }
            let hk = self.entries[(start + i) % RECORDER_CAP];
            if hk.utc_s >= since_utc_s {
                out[written] = hk;
                written += 1;
            }
        }
        written
    }

    pub(crate) const fn parts(&self) -> (&[Housekeeping; RECORDER_CAP], usize, usize) {
        (&self.entries, self.len, self.head)
    }

    pub(crate) const fn from_parts(
        entries: [Housekeeping; RECORDER_CAP],
        len: usize,
        head: usize,
    ) -> Self {
        Self { entries, len, head }
    }
}
