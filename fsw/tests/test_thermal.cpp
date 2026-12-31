#include "check.hpp"
#include "thermal.hpp"

#include <limits>

using namespace kestrel;

namespace {

/// Step only the battery heater, with the tank held warm.
bool step_battery(HeaterController& heaters, double temp_c, bool red_limit = false) {
    (void)heaters.update(temp_c, 5.0, red_limit, false);
    return heaters.battery.on;
}

void hysteresis_holds_state_between_setpoints() {
    HeaterController heaters;
    check(!step_battery(heaters, 6.5));
    check(step_battery(heaters, 4.9));
    check(step_battery(heaters, 7.9));
    check(!step_battery(heaters, 8.0));
    check(!step_battery(heaters, 5.0));
}

void dead_sensor_turns_the_heater_off() {
    HeaterController heaters;
    check(step_battery(heaters, 4.0));
    check(!step_battery(heaters, std::numeric_limits<double>::quiet_NaN()));
    check(!step_battery(heaters, -std::numeric_limits<double>::infinity()));
    check(step_battery(heaters, 4.0)); // and it works again once the sensor does
}

void each_heater_reports_its_own_change() {
    HeaterController heaters;
    const auto cold_tank = heaters.update(10.0, -5.1, false, false);
    check(!cold_tank.battery && cold_tank.tank);
    const auto cold_battery = heaters.update(4.0, -3.0, false, false);
    check(cold_battery.battery && !cold_battery.tank);
}

void override_counts_down_then_returns_to_auto() {
    HeaterController heaters;
    heaters.battery.set_mode(HeaterMode::Off, 3);
    for (int i = 0; i < 3; ++i) {
        check(!step_battery(heaters, 4.0));
        check(heaters.battery.mode == HeaterMode::Off); // what drove this tick, even the last one
    }
    check(step_battery(heaters, 4.0));
    check(heaters.battery.mode == HeaterMode::Auto);
}

void red_limit_cancels_override() {
    HeaterController heaters;
    heaters.battery.set_mode(HeaterMode::Off, 600);
    check(step_battery(heaters, -1.0, true));
    check(heaters.battery.mode == HeaterMode::Auto);
    check(heaters.battery.override_ticks == 0);
}

void auto_mode_ignores_a_duration() {
    Heater heater;
    heater.set_mode(HeaterMode::Auto, 500);
    check(heater.override_ticks == 0);
}

} // namespace

int main() {
    hysteresis_holds_state_between_setpoints();
    dead_sensor_turns_the_heater_off();
    each_heater_reports_its_own_change();
    override_counts_down_then_returns_to_auto();
    red_limit_cancels_override();
    auto_mode_ignores_a_duration();
}
