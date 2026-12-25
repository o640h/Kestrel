use std::f64::consts::TAU;

use crate::packets::{ActuatorCmd, Housekeeping, SensorTick};

const MU_EARTH: f64 = 3.986_004_418e14;
const R_EARTH: f64 = 6_378_137.0;
const WGS84_F: f64 = 1.0 / 298.257_223_563;
const WGS84_E2: f64 = WGS84_F * (2.0 - WGS84_F);

/// Convert WGS84 geodetic (lat_deg, alt_m) to true geocentric radius from Earth's centre (m).
fn geocentric_radius(lat_deg: f64, alt_m: f64) -> f64 {
    let lat = lat_deg.to_radians();
    let (sin_lat, cos_lat) = lat.sin_cos();
    let n = R_EARTH / (1.0 - WGS84_E2 * sin_lat * sin_lat).sqrt();
    let p = (n + alt_m) * cos_lat;
    let z = (n * (1.0 - WGS84_E2) + alt_m) * sin_lat;
    p.hypot(z)
}

/// Core onboard flight software state (no networking, zero heap allocation).
pub struct FlightSoftware {
    epoch_s: f64,
    orbit_num: u32,
    steps_executed: u64,
    prev_sample: Option<(f64, f64)>, // (utc_s, lat_deg)
    last_asc_node_s: Option<f64>,
    measured_period_s: Option<f64>,
    last_reply: Option<(u64, Housekeeping, ActuatorCmd)>,
}

impl FlightSoftware {
    #[must_use]
    pub fn new(epoch_s: f64, start_orbit: u32) -> Self {
        Self {
            epoch_s,
            orbit_num: start_orbit.max(1),
            steps_executed: 0,
            prev_sample: None,
            last_asc_node_s: None,
            measured_period_s: None,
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

        // Detect northbound equator crossings to count orbits and measure the exact nodal period
        if let Some((prev_utc, prev_lat)) = self.prev_sample
            && prev_lat < 0.0
            && sensor.lat_deg >= 0.0
        {
            self.orbit_num += 1;
            let frac = -prev_lat / (sensor.lat_deg - prev_lat);
            let crossing_s = prev_utc + frac * (sensor.utc_s - prev_utc);
            if let Some(prev_crossing) = self.last_asc_node_s {
                self.measured_period_s = Some(crossing_s - prev_crossing);
            }
            self.last_asc_node_s = Some(crossing_s);
        }
        self.prev_sample = Some((sensor.utc_s, sensor.lat_deg));

        let met_s = (sensor.utc_s - self.epoch_s).max(0.0);
        let period_s = self.measured_period_s.unwrap_or_else(|| {
            let r = geocentric_radius(sensor.lat_deg, sensor.alt_m);
            TAU * (r.powi(3) / MU_EARTH).sqrt()
        });
        let orbit_num = self.orbit_num;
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
            speed_m_s: sensor.speed_m_s,
            period_s,
            orbit_num,
            in_eclipse,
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
            lat_deg: 0.0,
            lon_deg: -0.1,
            alt_m: 525_000.0,
            speed_m_s: 7_600.0,
            sun_visible,
            array_power_w,
            battery_soc: 0.8,
            load_power_w: 100.0,
            shunted_power_w: 0.0,
            bus_temp_c: 18.0,
            battery_temp_c: 10.0,
            panel_temp_c: 20.0,
            tank_temp_c: 12.0,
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
        let (hk, cmd) = first.expect("tick 100 should produce a reply");
        assert_eq!(hk.in_eclipse, 1);
        assert_eq!(hk.met_s, 100.0);
        assert_eq!(cmd.tick, 100);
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
        let (hk, _) = fsw
            .step(sample_sensor(1, 1, 0.0))
            .expect("new tick should produce a reply");
        assert_eq!(hk.in_eclipse, 0);
        assert!((hk.period_s - 5707.6).abs() < 2.0);
    }

    #[test]
    fn polar_geodetic_altitude_does_not_inflate_period() {
        // At 90 deg N on a 525 km circular orbit, geodetic altitude is ~546.4 km (21.4 km polar flattening)
        let mut s_pole = sample_sensor(1, 1, 200.0);
        s_pole.lat_deg = 90.0;
        s_pole.alt_m = 525_000.0 + R_EARTH * WGS84_F;

        let mut fsw = FlightSoftware::new(1_000.0, 1);
        let (hk, _) = fsw.step(s_pole).expect("tick 1 should reply");
        assert!((hk.period_s - 5707.6).abs() < 1.0);
    }

    #[test]
    fn period_locks_onto_measured_ascending_node_crossings() {
        let mut fsw = FlightSoftware::new(0.0, 1);
        let true_period = 5700.0;

        // Simulate two northbound equator crossings separated by true_period
        for (tick, utc_s, lat_deg) in [
            (1, 9.0, -0.5),
            (2, 11.0, 0.5), // crossing 1 at t = 10.0 s
            (3, 5709.0, -0.5),
            (4, 5711.0, 0.5), // crossing 2 at t = 5710.0 s
        ] {
            let mut s = sample_sensor(tick, 1, 200.0);
            s.utc_s = utc_s;
            s.lat_deg = lat_deg;
            let (hk, _) = fsw.step(s).expect("tick should reply");
            if tick == 4 {
                assert!((hk.period_s - true_period).abs() < 1e-6);
            }
        }
    }

    #[test]
    fn orbit_number_at_day_365_only_increments_by_one_at_ascending_nodes() {
        let day_365_s = 365.0 * 86_400.0;
        let mut fsw = FlightSoftware::new(0.0, 5_520);
        let mut prev_orbit = 5_520;

        // Vary altitude (which wobbles estimated period) and cross equator northbound twice
        let samples = [
            (1, day_365_s, -1.0, 524_000.0),
            (2, day_365_s + 20.0, 1.0, 526_000.0), // crossing 1 -> 5521
            (3, day_365_s + 1_500.0, 80.0, 545_000.0),
            (4, day_365_s + 3_000.0, -1.0, 524_500.0), // southbound: no increment
            (5, day_365_s + 5_710.0, -0.5, 525_500.0),
            (6, day_365_s + 5_720.0, 0.5, 525_000.0), // crossing 2 -> 5522
        ];

        for (tick, utc_s, lat_deg, alt_m) in samples {
            let mut s = sample_sensor(tick, 1, 200.0);
            s.utc_s = utc_s;
            s.lat_deg = lat_deg;
            s.alt_m = alt_m;
            let (hk, _) = fsw.step(s).expect("tick should reply");
            assert!(hk.orbit_num == prev_orbit || hk.orbit_num == prev_orbit + 1);
            prev_orbit = hk.orbit_num;
        }
        assert_eq!(prev_orbit, 5_522);
    }
}
