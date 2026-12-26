use std::f64::consts::TAU;

pub const MU_EARTH: f64 = 3.986_004_418e14;
pub const R_EARTH: f64 = 6_378_137.0;
pub const WGS84_F: f64 = 1.0 / 298.257_223_563;
const WGS84_E2: f64 = WGS84_F * (2.0 - WGS84_F);

/// Convert WGS84 geodetic (lat_deg, alt_m) to true geocentric radius from Earth's centre (m).
#[must_use]
pub fn geocentric_radius(lat_deg: f64, alt_m: f64) -> f64 {
    let lat = lat_deg.to_radians();
    let (sin_lat, cos_lat) = lat.sin_cos();
    let n = R_EARTH / (1.0 - WGS84_E2 * sin_lat * sin_lat).sqrt();
    let p = (n + alt_m) * cos_lat;
    let z = (n * (1.0 - WGS84_E2) + alt_m) * sin_lat;
    p.hypot(z)
}

/// Counts orbits and measures the nodal period from northbound equator crossings.
pub struct OrbitTracker {
    orbit_num: u32,
    prev_sample: Option<(f64, f64)>, // (utc_s, lat_deg)
    last_asc_node_s: Option<f64>,
    measured_period_s: Option<f64>,
}

impl OrbitTracker {
    #[must_use]
    pub const fn new(start_orbit: u32) -> Self {
        Self {
            orbit_num: if start_orbit == 0 { 1 } else { start_orbit },
            prev_sample: None,
            last_asc_node_s: None,
            measured_period_s: None,
        }
    }

    /// Update tracker with the latest position sample and return (orbit_num, period_s).
    pub fn update(&mut self, utc_s: f64, lat_deg: f64, alt_m: f64) -> (u32, f64) {
        if let Some((prev_utc, prev_lat)) = self.prev_sample
            && prev_lat < 0.0
            && lat_deg >= 0.0
        {
            self.orbit_num += 1;
            let frac = -prev_lat / (lat_deg - prev_lat);
            let crossing_s = prev_utc + frac * (utc_s - prev_utc);
            if let Some(prev_crossing) = self.last_asc_node_s {
                self.measured_period_s = Some(crossing_s - prev_crossing);
            }
            self.last_asc_node_s = Some(crossing_s);
        }
        self.prev_sample = Some((utc_s, lat_deg));

        let period_s = self.measured_period_s.unwrap_or_else(|| {
            let r = geocentric_radius(lat_deg, alt_m);
            TAU * (r.powi(3) / MU_EARTH).sqrt()
        });
        (self.orbit_num, period_s)
    }

    pub(crate) const fn snapshot(&self) -> OrbitSnapshot {
        OrbitSnapshot {
            orbit_num: self.orbit_num,
            prev_sample: self.prev_sample,
            last_asc_node_s: self.last_asc_node_s,
            measured_period_s: self.measured_period_s,
        }
    }

    pub(crate) const fn from_snapshot(s: OrbitSnapshot) -> Self {
        Self {
            orbit_num: if s.orbit_num == 0 { 1 } else { s.orbit_num },
            prev_sample: s.prev_sample,
            last_asc_node_s: s.last_asc_node_s,
            measured_period_s: s.measured_period_s,
        }
    }
}

pub(crate) struct OrbitSnapshot {
    pub orbit_num: u32,
    pub prev_sample: Option<(f64, f64)>,
    pub last_asc_node_s: Option<f64>,
    pub measured_period_s: Option<f64>,
}
