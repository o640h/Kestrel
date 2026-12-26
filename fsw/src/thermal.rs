// Setpoints (deg c) matching missions/spacecraft.toml
pub const BAT_HEATER_ON_C: f64 = 5.0;
pub const BAT_HEATER_OFF_C: f64 = 8.0;
pub const TANK_HEATER_ON_C: f64 = -5.0;
pub const TANK_HEATER_OFF_C: f64 = -2.0;

/// Default manual override duration (30 mins) if ground omits a duration.
pub const DEFAULT_OVERRIDE_TICKS: u32 = 1_800;
/// Maximum allowed manual override duration (24 hours).
pub const MAX_OVERRIDE_TICKS: u32 = 86_400;

#[repr(u8)]
#[derive(Debug, Default, Clone, Copy, PartialEq, Eq)]
pub enum HeaterMode {
    #[default]
    Auto = crate::packets::HEATER_MODE_AUTO,
    On = crate::packets::HEATER_MODE_ON,
    Off = crate::packets::HEATER_MODE_OFF,
}

fn update_hysteresis(currently_on: bool, temp_c: f64, on_c: f64, off_c: f64) -> bool {
    if temp_c < on_c {
        true
    } else if temp_c >= off_c {
        false
    } else {
        currently_on
    }
}

fn step_heater(
    currently_on: bool,
    mode: &mut HeaterMode,
    override_ticks: &mut u32,
    temp_c: f64,
    on_c: f64,
    off_c: f64,
    red_limit_active: bool,
) -> bool {
    // Autonomous fault protection: a red temperature limit always cancels a manual override
    if red_limit_active && *mode != HeaterMode::Auto {
        *mode = HeaterMode::Auto;
        *override_ticks = 0;
    }

    let next_on = match *mode {
        HeaterMode::Auto => update_hysteresis(currently_on, temp_c, on_c, off_c),
        HeaterMode::On => true,
        HeaterMode::Off => false,
    };

    // Count down manual override timer so the heater returns to Auto even if contact is lost
    if *mode != HeaterMode::Auto {
        if *override_ticks > 1 {
            *override_ticks -= 1;
        } else {
            *mode = HeaterMode::Auto;
            *override_ticks = 0;
        }
    }

    next_on
}

/// Closed-loop on/off hysteresis controller for battery & tank heaters,
/// with timed manual overrides that yield to red temperature limits.
#[derive(Debug, Default, Clone, Copy)]
pub struct HeaterController {
    battery_on: bool,
    tank_on: bool,
    battery_mode: HeaterMode,
    tank_mode: HeaterMode,
    battery_override_ticks: u32,
    tank_override_ticks: u32,
}

impl HeaterController {
    #[must_use]
    pub const fn new() -> Self {
        Self {
            battery_on: false,
            tank_on: false,
            battery_mode: HeaterMode::Auto,
            tank_mode: HeaterMode::Auto,
            battery_override_ticks: 0,
            tank_override_ticks: 0,
        }
    }

    pub fn set_battery_mode(&mut self, mode: HeaterMode, duration_ticks: u32) {
        self.battery_mode = mode;
        self.battery_override_ticks = if mode == HeaterMode::Auto {
            0
        } else {
            duration_ticks
        };
    }

    pub fn set_tank_mode(&mut self, mode: HeaterMode, duration_ticks: u32) {
        self.tank_mode = mode;
        self.tank_override_ticks = if mode == HeaterMode::Auto {
            0
        } else {
            duration_ticks
        };
    }

    /// Update both heaters from the latest temperatures and red-limit flags.
    /// Returns (battery_changed, tank_changed) so the caller can log events.
    pub fn update(
        &mut self,
        battery_temp_c: f64,
        tank_temp_c: f64,
        bat_red_limit: bool,
        tank_red_limit: bool,
    ) -> (bool, bool) {
        let next_bat = step_heater(
            self.battery_on,
            &mut self.battery_mode,
            &mut self.battery_override_ticks,
            battery_temp_c,
            BAT_HEATER_ON_C,
            BAT_HEATER_OFF_C,
            bat_red_limit,
        );
        let next_tank = step_heater(
            self.tank_on,
            &mut self.tank_mode,
            &mut self.tank_override_ticks,
            tank_temp_c,
            TANK_HEATER_ON_C,
            TANK_HEATER_OFF_C,
            tank_red_limit,
        );
        let bat_changed = next_bat != self.battery_on;
        let tank_changed = next_tank != self.tank_on;
        self.battery_on = next_bat;
        self.tank_on = next_tank;
        (bat_changed, tank_changed)
    }

    #[must_use]
    pub const fn battery_on(&self) -> bool {
        self.battery_on
    }

    #[must_use]
    pub const fn tank_on(&self) -> bool {
        self.tank_on
    }

    #[must_use]
    pub const fn battery_mode(&self) -> HeaterMode {
        self.battery_mode
    }

    #[must_use]
    pub const fn tank_mode(&self) -> HeaterMode {
        self.tank_mode
    }

    pub(crate) const fn parts(&self) -> (bool, bool, HeaterMode, HeaterMode, u32, u32) {
        (
            self.battery_on,
            self.tank_on,
            self.battery_mode,
            self.tank_mode,
            self.battery_override_ticks,
            self.tank_override_ticks,
        )
    }

    pub(crate) const fn from_parts(
        battery_on: bool,
        tank_on: bool,
        battery_mode: HeaterMode,
        tank_mode: HeaterMode,
        battery_override_ticks: u32,
        tank_override_ticks: u32,
    ) -> Self {
        Self {
            battery_on,
            tank_on,
            battery_mode,
            tank_mode,
            battery_override_ticks,
            tank_override_ticks,
        }
    }
}
