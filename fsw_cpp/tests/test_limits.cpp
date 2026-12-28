#include "check.hpp"
#include "limits.hpp"

#include <cmath>
#include <limits>

using namespace kestrel;

namespace {

SensorTick nominal() {
    return {.battery_soc = 0.8, .bus_temp_c = 18.0, .battery_temp_c = 10.0, .tank_temp_c = 5.0};
}

void nominal_readings_stay_green() {
    LimitMonitor monitor;
    const auto change = monitor.update(nominal());
    check(change.tripped == 0 && change.cleared == 0 && monitor.flags() == 0);
}

void deadband_stops_flicker_near_a_boundary() {
    LimitMonitor monitor;
    SensorTick s = nominal();
    s.battery_temp_c = 2.9;
    check(monitor.update(s).tripped == LIMIT_BAT_TEMP_YELLOW);
    s.battery_temp_c = 3.2; // inside the 0.5 C deadband: still set
    check(monitor.update(s).cleared == 0 && monitor.flags() == LIMIT_BAT_TEMP_YELLOW);
    s.battery_temp_c = 3.5;
    check(monitor.update(s).cleared == LIMIT_BAT_TEMP_YELLOW && monitor.flags() == 0);
}

void charge_trips_low_only_and_clears_two_percent_higher() {
    LimitMonitor monitor;
    SensorTick s = nominal();
    s.battery_soc = 0.14;
    check(monitor.update(s).tripped == (LIMIT_BAT_SOC_YELLOW | LIMIT_BAT_SOC_RED));
    s.battery_soc = 0.17;
    check(monitor.update(s).cleared == LIMIT_BAT_SOC_RED);
    s.battery_soc = 0.31;
    check(monitor.flags() == LIMIT_BAT_SOC_YELLOW && monitor.update(s).cleared == 0);
    s.battery_soc = 0.32;
    check(monitor.update(s).cleared == LIMIT_BAT_SOC_YELLOW);
    s.battery_soc = 1.5; // no upper charge limit
    check(monitor.update(s).tripped == 0);
}

void non_finite_readings_trip_every_limit() {
    for (const double broken :
         {std::numeric_limits<double>::quiet_NaN(), std::numeric_limits<double>::infinity()}) {
        LimitMonitor monitor;
        const SensorTick s{.battery_soc = broken,
                           .bus_temp_c = broken,
                           .battery_temp_c = broken,
                           .tank_temp_c = broken};
        check(monitor.update(s).tripped == (YELLOW_MASK | RED_MASK));
    }
}

void each_bit_reads_its_own_sensor() {
    const SensorTick s = nominal();
    check(limit_reading(LIMIT_BAT_SOC_RED, s) == s.battery_soc);
    check(limit_reading(LIMIT_BAT_TEMP_YELLOW, s) == s.battery_temp_c);
    check(limit_reading(LIMIT_BUS_TEMP_RED, s) == s.bus_temp_c);
    check(limit_reading(LIMIT_TANK_TEMP_YELLOW, s) == s.tank_temp_c);
    check(std::isnan(limit_reading(0, s)));
}

} // namespace

int main() {
    nominal_readings_stay_green();
    deadband_stops_flicker_near_a_boundary();
    charge_trips_low_only_and_clears_two_percent_higher();
    non_finite_readings_trip_every_limit();
    each_bit_reads_its_own_sensor();
}
