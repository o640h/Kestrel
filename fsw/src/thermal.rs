// Setpoints (deg c) matching missions/spacecraft.toml
pub const BAT_HEATER_ON_C: f64 = 5.0;
pub const BAT_HEATER_OFF_C: f64 = 8.0;
pub const TANK_HEATER_ON_C: f64 = -5.0;
pub const TANK_HEATER_OFF_C: f64 = -2.0;

fn update_hysteresis(currently_on: bool, temp_c: f64, on_c: f64, off_c: f64) -> bool {
    if temp_c < on_c {
        true
    } else if temp_c >= off_c {
        false
    } else {
        currently_on
    }
}

/// Closed-loop on/off hysteresis controller for battery & tank heaters.
#[derive(Debug, Default, Clone, Copy)]
pub struct HeaterController {
    battery_on: bool,
    tank_on: bool,
}

impl HeaterController {
    #[must_use]
    pub const fn new() -> Self {
        Self {
            battery_on: false,
            tank_on: false,
        }
    }

    /// Update both heaters from the latest temperatures.
    /// Returns (battery_changed, tank_changed) so the caller can log events.
    pub fn update(&mut self, battery_temp_c: f64, tank_temp_c: f64) -> (bool, bool) {
        let next_bat = update_hysteresis(
            self.battery_on,
            battery_temp_c,
            BAT_HEATER_ON_C,
            BAT_HEATER_OFF_C,
        );
        let next_tank = update_hysteresis(
            self.tank_on,
            tank_temp_c,
            TANK_HEATER_ON_C,
            TANK_HEATER_OFF_C,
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
}
