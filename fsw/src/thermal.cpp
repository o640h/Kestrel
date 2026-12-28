#include "thermal.hpp"

#include <cmath>

namespace kestrel {

namespace {

bool hysteresis(bool currently_on, double temp_c, double on_c, double off_c) noexcept {
    // Off with a dead sensor: the bus alone keeps the battery and tank inside their limits
    if (!std::isfinite(temp_c) || temp_c >= off_c) {
        return false;
    }
    if (temp_c < on_c) {
        return true;
    }
    return currently_on;
}

} // namespace

std::optional<HeaterMode> heater_mode_from(std::uint8_t raw) noexcept {
    switch (raw) {
    case HEATER_MODE_AUTO:
        return HeaterMode::Auto;
    case HEATER_MODE_ON:
        return HeaterMode::On;
    case HEATER_MODE_OFF:
        return HeaterMode::Off;
    default:
        return std::nullopt;
    }
}

void Heater::set_mode(HeaterMode new_mode, std::uint32_t duration_ticks) noexcept {
    mode = new_mode;
    override_ticks = new_mode == HeaterMode::Auto ? 0 : duration_ticks;
}

bool Heater::update(double temp_c, double on_c, double off_c, bool red_limit_active) noexcept {
    // Autonomous fault protection: a red temperature limit always cancels a manual override
    if (red_limit_active) {
        set_mode(HeaterMode::Auto, 0);
    }

    const bool was_on = on;
    switch (mode) {
    case HeaterMode::Auto:
        on = hysteresis(on, temp_c, on_c, off_c);
        break;
    case HeaterMode::On:
        on = true;
        break;
    case HeaterMode::Off:
        on = false;
        break;
    }

    // Count down manual override timer so the heater returns to Auto even if contact is lost
    if (mode != HeaterMode::Auto) {
        if (override_ticks > 1) {
            override_ticks -= 1;
        } else {
            set_mode(HeaterMode::Auto, 0);
        }
    }
    return on != was_on;
}

HeaterController::Changed HeaterController::update(double battery_temp_c, double tank_temp_c,
                                                   bool battery_red_limit,
                                                   bool tank_red_limit) noexcept {
    return {
        .battery =
            battery.update(battery_temp_c, BAT_HEATER_ON_C, BAT_HEATER_OFF_C, battery_red_limit),
        .tank = tank.update(tank_temp_c, TANK_HEATER_ON_C, TANK_HEATER_OFF_C, tank_red_limit),
    };
}

} // namespace kestrel
