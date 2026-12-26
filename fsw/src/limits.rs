use crate::packets::SensorTick;
pub use crate::packets::{
    LIMIT_BAT_SOC_RED, LIMIT_BAT_SOC_YELLOW, LIMIT_BAT_TEMP_RED, LIMIT_BAT_TEMP_YELLOW,
    LIMIT_BUS_TEMP_RED, LIMIT_BUS_TEMP_YELLOW, LIMIT_TANK_TEMP_RED, LIMIT_TANK_TEMP_YELLOW,
};

// Limit thresholds (yellow sits outside normal heater range so normal cycling stays green)
const BAT_SOC_YELLOW: f64 = 0.30;
const BAT_SOC_YELLOW_CLEAR: f64 = 0.32;
const BAT_SOC_RED: f64 = 0.15;
const BAT_SOC_RED_CLEAR: f64 = 0.17;

const BAT_TEMP_YELLOW_LOW_C: f64 = 3.0;
const BAT_TEMP_YELLOW_HIGH_C: f64 = 40.0;
const BAT_TEMP_RED_LOW_C: f64 = 0.0;
const BAT_TEMP_RED_HIGH_C: f64 = 45.0;

const BUS_TEMP_YELLOW_LOW_C: f64 = 0.0;
const BUS_TEMP_YELLOW_HIGH_C: f64 = 40.0;
const BUS_TEMP_RED_LOW_C: f64 = -10.0;
const BUS_TEMP_RED_HIGH_C: f64 = 50.0;

const TANK_TEMP_YELLOW_LOW_C: f64 = -7.0;
const TANK_TEMP_YELLOW_HIGH_C: f64 = 45.0;
const TANK_TEMP_RED_LOW_C: f64 = -10.0;
const TANK_TEMP_RED_HIGH_C: f64 = 50.0;

const TEMP_DEADBAND_C: f64 = 0.5;

pub const YELLOW_MASK: u32 =
    LIMIT_BAT_SOC_YELLOW | LIMIT_BAT_TEMP_YELLOW | LIMIT_BUS_TEMP_YELLOW | LIMIT_TANK_TEMP_YELLOW;
pub const RED_MASK: u32 =
    LIMIT_BAT_SOC_RED | LIMIT_BAT_TEMP_RED | LIMIT_BUS_TEMP_RED | LIMIT_TANK_TEMP_RED;

/// The reading that a `LIMIT_*` bit watches.
#[must_use]
pub fn reading(bit: u32, s: &SensorTick) -> f64 {
    match bit {
        LIMIT_BAT_SOC_YELLOW | LIMIT_BAT_SOC_RED => s.battery_soc,
        LIMIT_BAT_TEMP_YELLOW | LIMIT_BAT_TEMP_RED => s.battery_temp_c,
        LIMIT_BUS_TEMP_YELLOW | LIMIT_BUS_TEMP_RED => s.bus_temp_c,
        LIMIT_TANK_TEMP_YELLOW | LIMIT_TANK_TEMP_RED => s.tank_temp_c,
        _ => f64::NAN,
    }
}

/// Single bits set in `flags`, highest first, so red comes before the yellow of the same limit.
pub fn bits(flags: u32) -> impl Iterator<Item = u32> {
    (0..u32::BITS)
        .rev()
        .map(|i| 1 << i)
        .filter(move |bit| flags & bit != 0)
}

fn check_low(active: bool, val: f64, trip: f64, clear: f64) -> bool {
    if !val.is_finite() || val < trip {
        true
    } else if val >= clear {
        false
    } else {
        active
    }
}

fn check_band(active: bool, val: f64, low: f64, high: f64, deadband: f64) -> bool {
    if !val.is_finite() || val < low || val > high {
        true
    } else if val >= low + deadband && val <= high - deadband {
        false
    } else {
        active
    }
}

/// Tracks green/yellow/red limit flags with deadband so boundary readings don't flicker.
#[derive(Debug, Default, Clone, Copy)]
pub struct LimitMonitor {
    flags: u32,
}

impl LimitMonitor {
    #[must_use]
    pub const fn new() -> Self {
        Self { flags: 0 }
    }

    #[must_use]
    pub const fn flags(&self) -> u32 {
        self.flags
    }

    pub(crate) const fn from_flags(flags: u32) -> Self {
        Self { flags }
    }

    /// Evaluate all limits for one SensorTick.
    /// Returns (newly_tripped_bits, newly_cleared_bits).
    pub fn update(&mut self, s: &SensorTick) -> (u32, u32) {
        let old = self.flags;
        let mut next: u32 = 0;

        if check_low(
            (old & LIMIT_BAT_SOC_YELLOW) != 0,
            s.battery_soc,
            BAT_SOC_YELLOW,
            BAT_SOC_YELLOW_CLEAR,
        ) {
            next |= LIMIT_BAT_SOC_YELLOW;
        }
        if check_low(
            (old & LIMIT_BAT_SOC_RED) != 0,
            s.battery_soc,
            BAT_SOC_RED,
            BAT_SOC_RED_CLEAR,
        ) {
            next |= LIMIT_BAT_SOC_RED;
        }
        if check_band(
            (old & LIMIT_BAT_TEMP_YELLOW) != 0,
            s.battery_temp_c,
            BAT_TEMP_YELLOW_LOW_C,
            BAT_TEMP_YELLOW_HIGH_C,
            TEMP_DEADBAND_C,
        ) {
            next |= LIMIT_BAT_TEMP_YELLOW;
        }
        if check_band(
            (old & LIMIT_BAT_TEMP_RED) != 0,
            s.battery_temp_c,
            BAT_TEMP_RED_LOW_C,
            BAT_TEMP_RED_HIGH_C,
            TEMP_DEADBAND_C,
        ) {
            next |= LIMIT_BAT_TEMP_RED;
        }
        if check_band(
            (old & LIMIT_BUS_TEMP_YELLOW) != 0,
            s.bus_temp_c,
            BUS_TEMP_YELLOW_LOW_C,
            BUS_TEMP_YELLOW_HIGH_C,
            TEMP_DEADBAND_C,
        ) {
            next |= LIMIT_BUS_TEMP_YELLOW;
        }
        if check_band(
            (old & LIMIT_BUS_TEMP_RED) != 0,
            s.bus_temp_c,
            BUS_TEMP_RED_LOW_C,
            BUS_TEMP_RED_HIGH_C,
            TEMP_DEADBAND_C,
        ) {
            next |= LIMIT_BUS_TEMP_RED;
        }
        if check_band(
            (old & LIMIT_TANK_TEMP_YELLOW) != 0,
            s.tank_temp_c,
            TANK_TEMP_YELLOW_LOW_C,
            TANK_TEMP_YELLOW_HIGH_C,
            TEMP_DEADBAND_C,
        ) {
            next |= LIMIT_TANK_TEMP_YELLOW;
        }
        if check_band(
            (old & LIMIT_TANK_TEMP_RED) != 0,
            s.tank_temp_c,
            TANK_TEMP_RED_LOW_C,
            TANK_TEMP_RED_HIGH_C,
            TEMP_DEADBAND_C,
        ) {
            next |= LIMIT_TANK_TEMP_RED;
        }

        let added = next & !old;
        let cleared = old & !next;
        self.flags = next;
        (added, cleared)
    }
}
