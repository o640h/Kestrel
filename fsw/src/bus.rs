use crate::events::{
    EVENT_BAT_HEATER_OFF, EVENT_BAT_HEATER_ON, EVENT_CMD_RECEIVED, EVENT_CMD_REJECTED,
    EVENT_ECLIPSE_ENTER, EVENT_ECLIPSE_EXIT, EVENT_FSW_RESTORED, EVENT_FSW_STARTED,
    EVENT_LIMIT_CLEARED, EVENT_LIMIT_RED, EVENT_LIMIT_YELLOW, EVENT_TANK_HEATER_OFF,
    EVENT_TANK_HEATER_ON, EventLog, SEV_INFO, SEV_RED, SEV_YELLOW, TickEvents,
};
use crate::limits::{self, LIMIT_BAT_TEMP_RED, LIMIT_TANK_TEMP_RED, LimitMonitor, RED_MASK};
use crate::orbit::OrbitTracker;
use crate::packets::{
    ACK_OK, ACK_REJECTED, ACK_UNKNOWN, ActuatorCmd, CMD_CLEAR_RECORDER, CMD_DUMP_STORED, CMD_PING,
    CMD_SET_HEATER, CMD_TIME_SYNC, Command, CommandAck, Event, HEATER_MODE_AUTO, HEATER_MODE_OFF,
    HEATER_MODE_ON, HEATER_TARGET_BATTERY, HEATER_TARGET_TANK, Housekeeping, SensorTick,
};
use crate::recorder::{DUMP_PAGE_SIZE, TelemetryRecorder};
use crate::thermal::{DEFAULT_OVERRIDE_TICKS, HeaterController, HeaterMode, MAX_OVERRIDE_TICKS};

/// Everything fsw emits for one tick (fixed-size, Copy, zero heap allocation).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct StepOutput {
    pub hk: Housekeeping,
    pub cmd: ActuatorCmd,
    pub events: TickEvents,
}

/// Core onboard flight software state (no networking, zero heap allocation).
pub struct FlightSoftware {
    pub(crate) epoch_s: f64,
    pub(crate) steps_executed: u64,
    pub(crate) orbit: OrbitTracker,
    pub(crate) prev_in_eclipse: Option<bool>,
    pub(crate) heaters: HeaterController,
    pub(crate) limits: LimitMonitor,
    pub(crate) event_log: EventLog,
    pub(crate) recorder: TelemetryRecorder,
    pub(crate) last_reply: Option<(u64, StepOutput)>,
    pub(crate) last_cmd: Option<(u32, u16, CommandAck)>,
    pending_restored_away_s: Option<f64>,
}

impl FlightSoftware {
    #[must_use]
    pub fn new(epoch_s: f64, start_orbit: u32) -> Self {
        Self {
            epoch_s,
            steps_executed: 0,
            orbit: OrbitTracker::new(start_orbit),
            prev_in_eclipse: None,
            heaters: HeaterController::new(),
            limits: LimitMonitor::new(),
            event_log: EventLog::new(),
            recorder: TelemetryRecorder::new(),
            last_reply: None,
            last_cmd: None,
            pending_restored_away_s: None,
        }
    }

    #[allow(clippy::too_many_arguments)]
    pub(crate) const fn from_state_parts(
        epoch_s: f64,
        steps_executed: u64,
        orbit: OrbitTracker,
        prev_in_eclipse: Option<bool>,
        heaters: HeaterController,
        limits: LimitMonitor,
        event_log: EventLog,
        recorder: TelemetryRecorder,
        last_reply: Option<(u64, StepOutput)>,
        last_cmd: Option<(u32, u16, CommandAck)>,
    ) -> Self {
        Self {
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
            pending_restored_away_s: None,
        }
    }

    /// Arm a one-shot EVENT_FSW_RESTORED to emit on the next step() after restoring from disk.
    pub fn arm_restored_event(&mut self, away_s: f64) {
        if away_s.is_finite() && away_s >= 1.0 {
            self.pending_restored_away_s = Some(away_s);
        }
    }

    #[must_use]
    pub fn last_tick(&self) -> Option<u64> {
        self.last_reply.map(|(tick, _)| tick)
    }

    #[must_use]
    pub fn steps_executed(&self) -> u64 {
        self.steps_executed
    }

    #[must_use]
    pub fn event_log_len(&self) -> usize {
        self.event_log.len()
    }

    #[must_use]
    pub const fn recorder_len(&self) -> usize {
        self.recorder.len()
    }

    /// Execute one uplinked telecommand (zero heap: caller supplies stack buffers).
    /// Returns (CommandAck, dumped_hk_count, dumped_event_count).
    pub fn handle_command(
        &mut self,
        cmd: Command,
        hk_out: &mut [Housekeeping],
        ev_out: &mut [Event],
    ) -> (CommandAck, usize, usize) {
        if cmd.cmd_id == CMD_DUMP_STORED {
            // Paged dump: at most DUMP_PAGE_SIZE HK frames per request; arg_u64 == 0 includes events
            let page_cap = hk_out.len().min(DUMP_PAGE_SIZE);
            let n_hk = self
                .recorder
                .copy_since(cmd.arg_f64, &mut hk_out[..page_cap]);
            let n_ev = if cmd.arg_u64 == 0 {
                self.event_log.copy_since(cmd.arg_f64, ev_out)
            } else {
                0
            };
            return (
                CommandAck {
                    seq_id: cmd.seq_id,
                    cmd_id: cmd.cmd_id,
                    status: ACK_OK,
                    value: (n_hk + n_ev) as f64,
                },
                n_hk,
                n_ev,
            );
        }

        // Deduplicate resent non-dump commands so side effects and events only happen once
        if cmd.seq_id != 0
            && let Some((prev_seq, prev_id, saved_ack)) = self.last_cmd
            && prev_seq == cmd.seq_id
            && prev_id == cmd.cmd_id
        {
            return (saved_ack, 0, 0);
        }

        let ack = match cmd.cmd_id {
            CMD_PING => CommandAck {
                seq_id: cmd.seq_id,
                cmd_id: cmd.cmd_id,
                status: ACK_OK,
                value: 0.0,
            },
            CMD_TIME_SYNC => {
                // Measures ground-vs-onboard clock offset (ms); does not adjust the clock yet
                let last_utc = self.last_reply.map_or(0.0, |(_, out)| out.hk.utc_s);
                let offset_ms = (cmd.arg_f64 - last_utc) * 1_000.0;
                CommandAck {
                    seq_id: cmd.seq_id,
                    cmd_id: cmd.cmd_id,
                    status: ACK_OK,
                    value: offset_ms,
                }
            }
            CMD_SET_HEATER => self.handle_set_heater(cmd),
            CMD_CLEAR_RECORDER => {
                let cleared = self.recorder.len();
                self.recorder.clear();
                CommandAck {
                    seq_id: cmd.seq_id,
                    cmd_id: cmd.cmd_id,
                    status: ACK_OK,
                    value: cleared as f64,
                }
            }
            _ => CommandAck {
                seq_id: cmd.seq_id,
                cmd_id: cmd.cmd_id,
                status: ACK_UNKNOWN,
                value: 0.0,
            },
        };

        if cmd.seq_id != 0 {
            self.last_cmd = Some((cmd.seq_id, cmd.cmd_id, ack));
        }

        let n_ev = if cmd.seq_id != 0 {
            let (tick, utc_s) = self
                .last_reply
                .map_or((0, self.epoch_s), |(t, out)| (t, out.hk.utc_s));
            let (event_id, severity) = if ack.status == ACK_OK {
                (EVENT_CMD_RECEIVED, SEV_INFO)
            } else {
                (EVENT_CMD_REJECTED, SEV_YELLOW)
            };
            let ev = Event {
                tick,
                utc_s,
                event_id,
                severity,
                limit: 0,
                value: f64::from(cmd.cmd_id),
            };
            self.event_log.push(ev);
            if !ev_out.is_empty() {
                ev_out[0] = ev;
                1
            } else {
                0
            }
        } else {
            0
        };

        (ack, 0, n_ev)
    }

    fn handle_set_heater(&mut self, cmd: Command) -> CommandAck {
        let reject = CommandAck {
            seq_id: cmd.seq_id,
            cmd_id: cmd.cmd_id,
            status: ACK_REJECTED,
            value: 0.0,
        };
        if cmd.arg_u64 >> 16 != 0 {
            return reject;
        }
        let target = ((cmd.arg_u64 >> 8) & 0xFF) as u8;
        let mode = match (cmd.arg_u64 & 0xFF) as u8 {
            HEATER_MODE_AUTO => HeaterMode::Auto,
            HEATER_MODE_ON => HeaterMode::On,
            HEATER_MODE_OFF => HeaterMode::Off,
            _ => return reject,
        };
        let duration_ticks = if mode == HeaterMode::Auto {
            0
        } else if cmd.arg_f64 == 0.0 {
            DEFAULT_OVERRIDE_TICKS
        } else if cmd.arg_f64.is_finite()
            && cmd.arg_f64 >= 1.0
            && cmd.arg_f64 <= f64::from(MAX_OVERRIDE_TICKS)
        {
            cmd.arg_f64.round() as u32
        } else {
            return reject;
        };

        let flags = self.limits.flags();
        match target {
            HEATER_TARGET_BATTERY => {
                if mode != HeaterMode::Auto && (flags & LIMIT_BAT_TEMP_RED != 0) {
                    return reject;
                }
                self.heaters.set_battery_mode(mode, duration_ticks);
            }
            HEATER_TARGET_TANK => {
                if mode != HeaterMode::Auto && (flags & LIMIT_TANK_TEMP_RED != 0) {
                    return reject;
                }
                self.heaters.set_tank_mode(mode, duration_ticks);
            }
            _ => return reject,
        }

        CommandAck {
            seq_id: cmd.seq_id,
            cmd_id: cmd.cmd_id,
            status: ACK_OK,
            value: f64::from(duration_ticks),
        }
    }

    /// Handle one SensorTick in lockstep.
    /// - Duplicate tick (== last): returns the saved reply without re-stepping.
    /// - Stale old tick (< last): returns None (ignored).
    /// - New tick (> last): steps once, saves the reply, and returns it.
    pub fn step(&mut self, sensor: SensorTick) -> Option<StepOutput> {
        if let Some((last_tick, out)) = self.last_reply {
            if sensor.tick == last_tick {
                return Some(out);
            }
            if sensor.tick < last_tick {
                return None;
            }
        }
        self.steps_executed += 1;

        let (orbit_num, period_s) = self
            .orbit
            .update(sensor.utc_s, sensor.lat_deg, sensor.alt_m);
        let mut events = TickEvents::new(sensor.tick, sensor.utc_s);
        if self.steps_executed == 1 {
            let away_s = self.pending_restored_away_s.take().unwrap_or(0.0);
            events.push(EVENT_FSW_STARTED, SEV_INFO, away_s);
        } else if let Some(away_s) = self.pending_restored_away_s.take() {
            events.push(EVENT_FSW_RESTORED, SEV_INFO, away_s);
        }

        // 1. Eclipse transitions
        let eclipsed = sensor.sun_visible == 0;
        if let Some(was) = self.prev_in_eclipse
            && eclipsed != was
        {
            let id = if eclipsed {
                EVENT_ECLIPSE_ENTER
            } else {
                EVENT_ECLIPSE_EXIT
            };
            events.push(id, SEV_INFO, sensor.battery_soc);
        }
        self.prev_in_eclipse = Some(eclipsed);

        // 2. Green / yellow / red limit monitors (run before heaters so red limits cancel overrides)
        let (added, cleared) = self.limits.update(&sensor);
        for bit in limits::bits(added) {
            let (id, severity) = if bit & RED_MASK != 0 {
                (EVENT_LIMIT_RED, SEV_RED)
            } else {
                (EVENT_LIMIT_YELLOW, SEV_YELLOW)
            };
            events.push_limit(id, severity, bit, limits::reading(bit, &sensor));
        }
        for bit in limits::bits(cleared) {
            let value = limits::reading(bit, &sensor);
            events.push_limit(EVENT_LIMIT_CLEARED, SEV_INFO, bit, value);
        }

        // 3. Closed-loop hysteresis heaters (with timed manual overrides yielding to red limits)
        let flags = self.limits.flags();
        let (bat_chg, tank_chg) = self.heaters.update(
            sensor.battery_temp_c,
            sensor.tank_temp_c,
            flags & LIMIT_BAT_TEMP_RED != 0,
            flags & LIMIT_TANK_TEMP_RED != 0,
        );
        if bat_chg {
            let id = if self.heaters.battery_on() {
                EVENT_BAT_HEATER_ON
            } else {
                EVENT_BAT_HEATER_OFF
            };
            events.push(id, SEV_INFO, sensor.battery_temp_c);
        }
        if tank_chg {
            let id = if self.heaters.tank_on() {
                EVENT_TANK_HEATER_ON
            } else {
                EVENT_TANK_HEATER_OFF
            };
            events.push(id, SEV_INFO, sensor.tank_temp_c);
        }
        self.event_log.extend(events.as_slice());

        // 4. Pack reply packets
        let battery_heater_on = u8::from(self.heaters.battery_on());
        let tank_heater_on = u8::from(self.heaters.tank_on());
        let cmd = ActuatorCmd {
            tick: sensor.tick,
            battery_heater_on,
            tank_heater_on,
        };
        let next_recorded = self.recorder.len_after(sensor.tick);
        let hk = Housekeeping {
            tick: sensor.tick,
            utc_s: sensor.utc_s,
            met_s: (sensor.utc_s - self.epoch_s).max(0.0),
            x_m: sensor.x_m,
            y_m: sensor.y_m,
            z_m: sensor.z_m,
            vx_m_s: sensor.vx_m_s,
            vy_m_s: sensor.vy_m_s,
            vz_m_s: sensor.vz_m_s,
            lat_deg: sensor.lat_deg,
            lon_deg: sensor.lon_deg,
            alt_m: sensor.alt_m,
            speed_m_s: sensor.speed_m_s,
            period_s,
            orbit_num,
            in_eclipse: u8::from(eclipsed),
            array_power_w: sensor.array_power_w,
            battery_soc: sensor.battery_soc,
            load_power_w: sensor.load_power_w,
            shunted_power_w: sensor.shunted_power_w,
            bus_temp_c: sensor.bus_temp_c,
            battery_temp_c: sensor.battery_temp_c,
            panel_temp_c: sensor.panel_temp_c,
            tank_temp_c: sensor.tank_temp_c,
            battery_heater_on,
            tank_heater_on,
            battery_heater_mode: self.heaters.battery_mode() as u8,
            tank_heater_mode: self.heaters.tank_mode() as u8,
            limit_flags: self.limits.flags(),
            event_count: u8::try_from(events.len()).unwrap_or(u8::MAX),
            recorder_frames: u16::try_from(next_recorded).unwrap_or(u16::MAX),
        };

        self.recorder.record(hk);
        let out = StepOutput { hk, cmd, events };
        self.last_reply = Some((sensor.tick, out));
        Some(out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::limits::{LIMIT_BAT_SOC_RED, LIMIT_BAT_TEMP_YELLOW, LIMIT_BUS_TEMP_RED};
    use crate::orbit::{R_EARTH, WGS84_F};

    fn sample_sensor(tick: u64, sun_visible: u8, array_power_w: f64) -> SensorTick {
        SensorTick {
            tick,
            utc_s: 1_000.0 + tick as f64,
            x_m: 6_903_137.0,
            y_m: 0.0,
            z_m: 0.0,
            vx_m_s: 0.0,
            vy_m_s: 7_600.0,
            vz_m_s: 0.0,
            lat_deg: 0.0,
            lon_deg: -0.1,
            alt_m: 525_000.0,
            speed_m_s: 7_600.0,
            sun_visible,
            array_power_w,
            battery_soc: 0.8,
            load_power_w: 60.0,
            shunted_power_w: 0.0,
            bus_temp_c: 18.0,
            battery_temp_c: 10.0,
            panel_temp_c: 20.0,
            tank_temp_c: 5.0,
        }
    }

    #[test]
    fn resent_tick_returns_saved_reply_without_stepping_twice() {
        let mut fsw = FlightSoftware::new(1_000.0, 1);
        let s100 = sample_sensor(100, 0, 0.0);

        let first = fsw.step(s100);
        let retry = fsw.step(s100);

        assert_eq!(first, retry);
        assert_eq!(fsw.steps_executed(), 1);
        let out = first.expect("tick 100 should produce a reply");
        assert_eq!(out.hk.in_eclipse, 1);
        assert_eq!(out.hk.met_s, 100.0);
        assert_eq!(out.cmd.tick, 100);
    }

    #[test]
    fn stale_old_tick_is_ignored() {
        let mut fsw = FlightSoftware::new(1_000.0, 1);
        assert!(fsw.step(sample_sensor(100, 1, 320.0)).is_some());
        assert!(fsw.step(sample_sensor(101, 1, 320.0)).is_some());
        assert!(fsw.step(sample_sensor(100, 1, 320.0)).is_none());
        assert_eq!(fsw.steps_executed(), 2);
    }

    #[test]
    fn sunlit_even_when_deck_power_is_zero_near_horizon() {
        let mut fsw = FlightSoftware::new(1_000.0, 1);
        let out = fsw
            .step(sample_sensor(1, 1, 0.0))
            .expect("new tick should produce a reply");
        assert_eq!(out.hk.in_eclipse, 0);
        assert!((out.hk.period_s - 5707.6).abs() < 2.0);
    }

    #[test]
    fn polar_geodetic_altitude_does_not_inflate_period() {
        let mut s_pole = sample_sensor(1, 1, 200.0);
        s_pole.lat_deg = 90.0;
        s_pole.alt_m = 525_000.0 + R_EARTH * WGS84_F;

        let mut fsw = FlightSoftware::new(1_000.0, 1);
        let out = fsw.step(s_pole).expect("tick 1 should reply");
        assert!((out.hk.period_s - 5707.6).abs() < 1.0);
    }

    #[test]
    fn period_locks_onto_measured_ascending_node_crossings() {
        let mut fsw = FlightSoftware::new(0.0, 1);
        let true_period = 5700.0;

        for (tick, utc_s, lat_deg) in [
            (1, 9.0, -0.5),
            (2, 11.0, 0.5),
            (3, 5709.0, -0.5),
            (4, 5711.0, 0.5),
        ] {
            let mut s = sample_sensor(tick, 1, 200.0);
            s.utc_s = utc_s;
            s.lat_deg = lat_deg;
            let out = fsw.step(s).expect("tick should reply");
            if tick == 4 {
                assert!((out.hk.period_s - true_period).abs() < 1e-6);
            }
        }
    }

    #[test]
    fn orbit_number_at_day_365_only_increments_by_one_at_ascending_nodes() {
        let day_365_s = 365.0 * 86_400.0;
        let mut fsw = FlightSoftware::new(0.0, 5_520);
        let mut prev_orbit = 5_520;

        let samples = [
            (1, day_365_s, -1.0, 524_000.0),
            (2, day_365_s + 20.0, 1.0, 526_000.0),
            (3, day_365_s + 1_500.0, 80.0, 545_000.0),
            (4, day_365_s + 3_000.0, -1.0, 524_500.0),
            (5, day_365_s + 5_710.0, -0.5, 525_500.0),
            (6, day_365_s + 5_720.0, 0.5, 525_000.0),
        ];

        for (tick, utc_s, lat_deg, alt_m) in samples {
            let mut s = sample_sensor(tick, 1, 200.0);
            s.utc_s = utc_s;
            s.lat_deg = lat_deg;
            s.alt_m = alt_m;
            let out = fsw.step(s).expect("tick should reply");
            assert!(out.hk.orbit_num == prev_orbit || out.hk.orbit_num == prev_orbit + 1);
            prev_orbit = out.hk.orbit_num;
        }
        assert_eq!(prev_orbit, 5_522);
    }

    #[test]
    fn battery_heater_hysteresis_turns_on_at_5_off_at_8_without_warning() {
        let mut fsw = FlightSoftware::new(0.0, 1);

        let temps_and_expected = [
            (1, 6.5, 0),
            (2, 4.9, 1), // normal heater on -> no yellow warning
            (3, 6.5, 1),
            (4, 7.9, 1),
            (5, 8.0, 0),
            (6, 6.0, 0),
        ];

        for (tick, temp_c, expected_on) in temps_and_expected {
            let mut s = sample_sensor(tick, 1, 200.0);
            s.battery_temp_c = temp_c;
            let out = fsw.step(s).expect("tick should reply");
            assert_eq!(out.cmd.battery_heater_on, expected_on);
            assert_eq!(out.hk.battery_heater_on, expected_on);
            assert_eq!(out.hk.limit_flags, 0);
        }
    }

    #[test]
    fn tank_heater_hysteresis_turns_on_at_minus_5_off_at_minus_2_without_warning() {
        let mut fsw = FlightSoftware::new(0.0, 1);

        for (tick, temp_c, expected_on) in [
            (1, -3.0, 0),
            (2, -5.1, 1),
            (3, -3.5, 1),
            (4, -2.0, 0),
            (5, -4.0, 0),
        ] {
            let mut s = sample_sensor(tick, 1, 200.0);
            s.tank_temp_c = temp_c;
            let out = fsw.step(s).expect("tick should reply");
            assert_eq!(out.cmd.tank_heater_on, expected_on);
            assert_eq!(out.hk.limit_flags, 0);
        }
    }

    #[test]
    fn duplicate_tick_does_not_retrigger_heater_or_duplicate_events() {
        let mut fsw = FlightSoftware::new(0.0, 1);
        let mut cold = sample_sensor(10, 0, 0.0);
        cold.battery_temp_c = 4.5;

        let first = fsw.step(cold).expect("first tick 10");
        let log_len_after_first = fsw.event_log_len();
        assert_eq!(first.cmd.battery_heater_on, 1);
        assert_eq!(first.events.len(), 2); // FSW_STARTED + BAT_HEATER_ON

        let retry = fsw.step(cold).expect("retry tick 10");
        assert_eq!(first, retry);
        assert_eq!(fsw.event_log_len(), log_len_after_first);
    }

    #[test]
    fn limit_flags_do_not_flicker_near_boundary() {
        let mut fsw = FlightSoftware::new(0.0, 1);

        // Trip battery temp yellow (< 3.0 C)
        let mut s1 = sample_sensor(1, 1, 200.0);
        s1.battery_temp_c = 2.9;
        let out1 = fsw.step(s1).expect("tick 1");
        assert_ne!(out1.hk.limit_flags & LIMIT_BAT_TEMP_YELLOW, 0);

        // Hover at 3.2 C (inside 0.5 C deadband): stays set, no clear event
        let mut s2 = sample_sensor(2, 1, 200.0);
        s2.battery_temp_c = 3.2;
        let out2 = fsw.step(s2).expect("tick 2");
        assert_ne!(out2.hk.limit_flags & LIMIT_BAT_TEMP_YELLOW, 0);
        assert_eq!(out2.events.len(), 0);

        // Clear once above 3.5 C
        let mut s3 = sample_sensor(3, 1, 200.0);
        s3.battery_temp_c = 3.6;
        let out3 = fsw.step(s3).expect("tick 3");
        assert_eq!(out3.hk.limit_flags & LIMIT_BAT_TEMP_YELLOW, 0);
        assert_eq!(out3.events.as_slice()[0].event_id, EVENT_LIMIT_CLEARED);
    }

    #[test]
    fn red_and_high_temperature_limits_trip_and_emit_alarms() {
        let mut fsw = FlightSoftware::new(0.0, 1);
        let mut hot = sample_sensor(1, 1, 200.0);
        hot.battery_soc = 0.12; // red (< 0.15)
        hot.bus_temp_c = 52.0; // too hot red (> 50 C)

        let out = fsw.step(hot).expect("tick 1");
        assert_ne!(out.hk.limit_flags & LIMIT_BAT_SOC_RED, 0);
        assert_ne!(out.hk.limit_flags & LIMIT_BUS_TEMP_RED, 0);
        // One event per limit, each with the reading that crossed it
        let red = |limit| {
            out.events
                .as_slice()
                .iter()
                .find(|e| e.event_id == EVENT_LIMIT_RED && e.limit == limit)
                .map(|e| e.value)
        };
        assert_eq!(red(LIMIT_BAT_SOC_RED), Some(0.12));
        assert_eq!(red(LIMIT_BUS_TEMP_RED), Some(52.0));
    }

    #[test]
    fn non_finite_sensor_reading_trips_red_limit() {
        let mut fsw = FlightSoftware::new(0.0, 1);
        let mut broken = sample_sensor(1, 1, 200.0);
        broken.battery_soc = f64::NAN;
        broken.battery_temp_c = f64::NAN;
        broken.bus_temp_c = f64::NAN;
        broken.tank_temp_c = f64::NAN;

        let out = fsw.step(broken).expect("tick 1");
        assert_ne!(out.hk.limit_flags & LIMIT_BAT_SOC_RED, 0);
        assert_ne!(out.hk.limit_flags & crate::limits::LIMIT_BAT_TEMP_RED, 0);
        assert_eq!(out.events.len(), 9); // FSW_STARTED + every limit reported, none dropped
    }

    #[test]
    fn event_log_has_fixed_capacity_and_wraps_without_panicking() {
        let mut fsw = FlightSoftware::new(0.0, 1);
        for tick in 1..=200 {
            let sun_visible = u8::from(tick % 2 == 0);
            let _ = fsw.step(sample_sensor(tick, sun_visible, 100.0));
        }
        assert_eq!(fsw.event_log_len(), crate::events::EVENT_LOG_CAP);
    }

    #[test]
    fn recorder_stores_on_stride_and_dump_stored_returns_chronological_data() {
        let mut fsw = FlightSoftware::new(1_000.0, 1);
        for tick in 0..=90 {
            let sun_visible = u8::from(tick < 45);
            let _ = fsw.step(sample_sensor(tick, sun_visible, 200.0));
        }
        // Ticks 0, 30, 60, 90 recorded on 30 s stride
        assert_eq!(fsw.recorder_len(), 4);

        // Verify hk.recorder_frames increments 1, 2, 3 every 30 ticks and caps at RECORDER_CAP
        let mut fsw2 = FlightSoftware::new(0.0, 1);
        assert_eq!(
            fsw2.step(sample_sensor(0, 1, 200.0))
                .unwrap()
                .hk
                .recorder_frames,
            1
        );
        assert_eq!(
            fsw2.step(sample_sensor(15, 1, 200.0))
                .unwrap()
                .hk
                .recorder_frames,
            1
        );
        assert_eq!(
            fsw2.step(sample_sensor(30, 1, 200.0))
                .unwrap()
                .hk
                .recorder_frames,
            2
        );
        assert_eq!(
            fsw2.step(sample_sensor(60, 1, 200.0))
                .unwrap()
                .hk
                .recorder_frames,
            3
        );
        for i in 3..520u64 {
            let out = fsw2.step(sample_sensor(i * 30, 1, 200.0)).unwrap();
            assert_eq!(
                out.hk.recorder_frames,
                ((i + 1) as usize).min(crate::recorder::RECORDER_CAP) as u16
            );
        }

        let mut hk_buf = [crate::recorder::EMPTY_HK; 16];
        let mut ev_buf = [crate::events::EMPTY_EVENT; 16];
        let dump = Command {
            seq_id: 5,
            cmd_id: CMD_DUMP_STORED,
            arg_u64: 0,
            arg_f64: 1_030.0, // ticks >= 30 -> 30, 60, 90 (3 frames) + eclipse event at tick 45
        };
        let (ack, n_hk, n_ev) = fsw.handle_command(dump, &mut hk_buf, &mut ev_buf);
        assert_eq!(ack.status, ACK_OK);
        assert_eq!(n_hk, 3);
        assert_eq!(hk_buf[0].tick, 30);
        assert_eq!(hk_buf[1].tick, 60);
        assert_eq!(hk_buf[2].tick, 90);
        assert_eq!(n_ev, 1);
        assert_eq!(ev_buf[0].event_id, EVENT_ECLIPSE_ENTER);
    }

    #[test]
    fn ping_time_sync_and_unknown_commands_return_proper_acks() {
        let mut fsw = FlightSoftware::new(1_000.0, 1);
        let _ = fsw.step(sample_sensor(10, 1, 200.0)); // utc_s = 1010.0

        let mut hk_buf = [crate::recorder::EMPTY_HK; 4];
        let mut ev_buf = [crate::events::EMPTY_EVENT; 4];

        let (ack_ping, _, _) = fsw.handle_command(
            Command {
                seq_id: 1,
                cmd_id: CMD_PING,
                arg_u64: 0,
                arg_f64: 0.0,
            },
            &mut hk_buf,
            &mut ev_buf,
        );
        assert_eq!(ack_ping.status, ACK_OK);

        let (ack_sync, _, _) = fsw.handle_command(
            Command {
                seq_id: 2,
                cmd_id: CMD_TIME_SYNC,
                arg_u64: 0,
                arg_f64: 1_010.005, // +5 ms ahead
            },
            &mut hk_buf,
            &mut ev_buf,
        );
        assert_eq!(ack_sync.status, ACK_OK);
        assert!((ack_sync.value - 5.0).abs() < 1e-6);

        let (ack_unk, _, n_ev_unk) = fsw.handle_command(
            Command {
                seq_id: 3,
                cmd_id: 999,
                arg_u64: 0,
                arg_f64: 0.0,
            },
            &mut hk_buf,
            &mut ev_buf,
        );
        assert_eq!(ack_unk.status, ACK_UNKNOWN);
        assert_eq!(n_ev_unk, 1);
        assert_eq!(ev_buf[0].event_id, EVENT_CMD_REJECTED);
    }

    #[test]
    fn set_heater_override_expires_yields_to_red_limit_and_deduplicates() {
        let mut fsw = FlightSoftware::new(1_000.0, 1);
        let mut hk_buf = [crate::recorder::EMPTY_HK; 4];
        let mut ev_buf = [crate::events::EMPTY_EVENT; 4];

        // Force battery heater OFF for 3 ticks even though temp is 4 C (below 5 C hysteresis)
        let cmd_off = Command {
            seq_id: 10,
            cmd_id: CMD_SET_HEATER,
            arg_u64: (u64::from(HEATER_TARGET_BATTERY) << 8) | u64::from(HEATER_MODE_OFF),
            arg_f64: 3.0,
        };
        let (ack, _, n_ev) = fsw.handle_command(cmd_off, &mut hk_buf, &mut ev_buf);
        assert_eq!(ack.status, ACK_OK);
        assert_eq!(ack.value, 3.0);
        assert_eq!(n_ev, 1);
        assert_eq!(ev_buf[0].event_id, EVENT_CMD_RECEIVED);

        // Resent command with same seq_id returns cached ack and emits no duplicate event
        let (dup_ack, _, dup_ev) = fsw.handle_command(cmd_off, &mut hk_buf, &mut ev_buf);
        assert_eq!(dup_ack, ack);
        assert_eq!(dup_ev, 0);

        for tick in 1..=3 {
            let mut s = sample_sensor(tick, 1, 200.0);
            s.battery_temp_c = 4.0;
            let out = fsw.step(s).expect("tick");
            assert_eq!(out.cmd.battery_heater_on, 0);
        }
        // Tick 4: override expired -> returns to Auto and turns heater ON at 4 C
        let mut s4 = sample_sensor(4, 1, 200.0);
        s4.battery_temp_c = 4.0;
        let out4 = fsw.step(s4).expect("tick 4");
        assert_eq!(out4.cmd.battery_heater_on, 1);

        // Force battery heater OFF again, then hit red cold limit (< 0 C): red limit wins
        let cmd_off2 = Command {
            seq_id: 11,
            cmd_id: CMD_SET_HEATER,
            arg_u64: (u64::from(HEATER_TARGET_BATTERY) << 8) | u64::from(HEATER_MODE_OFF),
            arg_f64: 600.0,
        };
        let (ack2, _, _) = fsw.handle_command(cmd_off2, &mut hk_buf, &mut ev_buf);
        assert_eq!(ack2.status, ACK_OK);

        let mut s5 = sample_sensor(5, 1, 200.0);
        s5.battery_temp_c = -1.0; // red limit (< 0 C)
        let out5 = fsw.step(s5).expect("tick 5");
        assert_eq!(out5.cmd.battery_heater_on, 1);
        assert_eq!(out5.hk.battery_heater_mode, HEATER_MODE_AUTO);

        // Requesting an override while the red limit is active must be rejected immediately
        let cmd_during_red = Command {
            seq_id: 12,
            cmd_id: CMD_SET_HEATER,
            arg_u64: (u64::from(HEATER_TARGET_BATTERY) << 8) | u64::from(HEATER_MODE_OFF),
            arg_f64: 60.0,
        };
        let (ack_red, _, _) = fsw.handle_command(cmd_during_red, &mut hk_buf, &mut ev_buf);
        assert_eq!(ack_red.status, ACK_REJECTED);

        // Sub-second duration (< 1 s) must be rejected instead of rounding to 0
        let cmd_subsec = Command {
            seq_id: 13,
            cmd_id: CMD_SET_HEATER,
            arg_u64: (u64::from(HEATER_TARGET_TANK) << 8) | u64::from(HEATER_MODE_ON),
            arg_f64: 0.3,
        };
        let (ack_sub, _, _) = fsw.handle_command(cmd_subsec, &mut hk_buf, &mut ev_buf);
        assert_eq!(ack_sub.status, ACK_REJECTED);
    }

    #[test]
    fn clear_recorder_resets_stored_frames_and_is_idempotent() {
        let mut fsw = FlightSoftware::new(1_000.0, 1);
        for tick in [0, 30, 60] {
            let _ = fsw.step(sample_sensor(tick, 1, 200.0));
        }
        assert_eq!(fsw.recorder_len(), 3);

        let mut hk_buf = [crate::recorder::EMPTY_HK; 4];
        let mut ev_buf = [crate::events::EMPTY_EVENT; 4];
        let clear_cmd = Command {
            seq_id: 20,
            cmd_id: CMD_CLEAR_RECORDER,
            arg_u64: 0,
            arg_f64: 0.0,
        };
        let (ack, _, n_ev) = fsw.handle_command(clear_cmd, &mut hk_buf, &mut ev_buf);
        assert_eq!(ack.status, ACK_OK);
        assert_eq!(ack.value, 3.0);
        assert_eq!(n_ev, 1);
        assert_eq!(fsw.recorder_len(), 0);

        // Recording a new frame, then resending the old CLEAR_RECORDER seq_id must not clear it
        let _ = fsw.step(sample_sensor(90, 1, 200.0));
        assert_eq!(fsw.recorder_len(), 1);
        let (dup_ack, _, dup_ev) = fsw.handle_command(clear_cmd, &mut hk_buf, &mut ev_buf);
        assert_eq!(dup_ack, ack);
        assert_eq!(dup_ev, 0);
        assert_eq!(fsw.recorder_len(), 1);
    }
}
