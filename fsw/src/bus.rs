use std::f64::consts::TAU;

use crate::packets::{ActuatorCmd, Housekeeping, SensorTick};

const MU_EARTH: f64 = 3.986_004_418e14;
const R_EARTH: f64 = 6_378_137.0;

/// Core onboard flight software state (no networking, zero heap allocation).
pub struct FlightSoftware {
    epoch_s: f64,
    steps_executed: u64,
    last_reply: Option<(u64, Housekeeping, ActuatorCmd)>,
}

impl FlightSoftware {
    #[must_use]
    pub fn new(epoch_s: f64) -> Self {
        Self {
            epoch_s,
            steps_executed: 0,
            last_reply: None,
        }
    }

    #[must_use]
    pub fn steps_executed(&self) -> u64 {
        self.steps_executed
    }

    /// Handle one SensorTick in lockstep.
    /// - Duplicate tick (== last): returns the saved reply without re-stepping.
    /// - Stale old tick (< last): returns None (ignored).
    /// - New tick (> last): steps once, saves the reply, and returns it.
    pub fn step(&mut self, sensor: SensorTick) -> Option<(Housekeeping, ActuatorCmd)> {
        if let Some((last_tick, hk, cmd)) = self.last_reply {
            if sensor.tick == last_tick {
                return Some((hk, cmd));
            }
            if sensor.tick < last_tick {
                return None;
            }
        }

        self.steps_executed += 1;

        let met_s = (sensor.utc_s - self.epoch_s).max(0.0);
        let a = R_EARTH + sensor.alt_m;
        let period_s = TAU * (a.powi(3) / MU_EARTH).sqrt();
        let in_eclipse = u8::from(sensor.sun_visible == 0);

        // Heaters and limit checks arrive later in Phase 2
        let battery_heater_on = 0;
        let tank_heater_on = 0;
        let limit_flags = 0;

        let cmd = ActuatorCmd {
            tick: sensor.tick,
            battery_heater_on,
            tank_heater_on,
        };

        let hk = Housekeeping {
            tick: sensor.tick,
            utc_s: sensor.utc_s,
            met_s,
            lat_deg: sensor.lat_deg,
            lon_deg: sensor.lon_deg,
            alt_m: sensor.alt_m,
            period_s,
            in_eclipse,
            array_power_w: sensor.array_power_w,
            battery_soc: sensor.battery_soc,
            load_power_w: sensor.load_power_w,
            bus_temp_c: sensor.bus_temp_c,
            battery_temp_c: sensor.battery_temp_c,
            panel_temp_c: sensor.panel_temp_c,
            tank_temp_c: sensor.tank_temp_c,
            battery_heater_on,
            tank_heater_on,
            limit_flags,
        };

        self.last_reply = Some((sensor.tick, hk, cmd));
        Some((hk, cmd))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_sensor(tick: u64, sun_visible: u8, array_power_w: f64) -> SensorTick {
        SensorTick {
            tick,
            utc_s: 1_000.0 + tick as f64,
            lat_deg: 51.5,
            lon_deg: -0.1,
            alt_m: 525_000.0,
            sun_visible,
            array_power_w,
            battery_soc: 0.8,
            load_power_w: 100.0,
            bus_temp_c: 18.0,
            battery_temp_c: 10.0,
            panel_temp_c: 20.0,
            tank_temp_c: 12.0,
        }
    }

    #[test]
    fn resent_tick_returns_saved_reply_without_stepping_twice() {
        let mut fsw = FlightSoftware::new(1_000.0);
        let s100 = sample_sensor(100, 0, 0.0);

        let first = fsw.step(s100);
        let retry = fsw.step(s100);

        assert_eq!(first, retry);
        assert_eq!(fsw.steps_executed(), 1);
        let (hk, cmd) = first.expect("tick 100 should produce a reply");
        assert_eq!(hk.in_eclipse, 1);
        assert_eq!(hk.met_s, 100.0);
        assert_eq!(cmd.tick, 100);
    }

    #[test]
    fn stale_old_tick_is_ignored() {
        let mut fsw = FlightSoftware::new(1_000.0);
        assert!(fsw.step(sample_sensor(100, 1, 320.0)).is_some());
        assert!(fsw.step(sample_sensor(101, 1, 320.0)).is_some());
        assert!(fsw.step(sample_sensor(100, 1, 320.0)).is_none());
        assert_eq!(fsw.steps_executed(), 2);
    }

    #[test]
    fn sunlit_even_when_deck_power_is_zero_near_horizon() {
        let mut fsw = FlightSoftware::new(1_000.0);
        let (hk, _) = fsw
            .step(sample_sensor(1, 1, 0.0))
            .expect("new tick should produce a reply");
        assert_eq!(hk.in_eclipse, 0);
        assert!((hk.period_s - 5707.6).abs() < 2.0);
    }
}
