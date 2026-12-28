#include "limits.hpp"

#include <array>
#include <cmath>
#include <limits>

namespace kestrel {

namespace {

constexpr double INF = std::numeric_limits<double>::infinity();
constexpr double TEMP_DEADBAND_C = 0.5;

/// One limit: tripped outside `low..high`, cleared once back inside `clear_low..clear_high`.
struct Limit {
    std::uint32_t bit;
    double low;
    double high;
    double clear_low;
    double clear_high;
};

constexpr Limit charge_limit(std::uint32_t bit, double low, double clear_low) noexcept {
    return {.bit = bit, .low = low, .high = INF, .clear_low = clear_low, .clear_high = INF};
}

constexpr Limit temp_limit(std::uint32_t bit, double low_c, double high_c) noexcept {
    return {.bit = bit,
            .low = low_c,
            .high = high_c,
            .clear_low = low_c + TEMP_DEADBAND_C,
            .clear_high = high_c - TEMP_DEADBAND_C};
}

// Yellow sits outside normal heater range so normal cycling stays green
constexpr std::array<Limit, 8> LIMITS{
    charge_limit(LIMIT_BAT_SOC_YELLOW, 0.30, 0.32), charge_limit(LIMIT_BAT_SOC_RED, 0.15, 0.17),
    temp_limit(LIMIT_BAT_TEMP_YELLOW, 3.0, 40.0),   temp_limit(LIMIT_BAT_TEMP_RED, 0.0, 45.0),
    temp_limit(LIMIT_BUS_TEMP_YELLOW, 0.0, 40.0),   temp_limit(LIMIT_BUS_TEMP_RED, -10.0, 50.0),
    temp_limit(LIMIT_TANK_TEMP_YELLOW, -7.0, 45.0), temp_limit(LIMIT_TANK_TEMP_RED, -10.0, 50.0),
};

bool is_tripped(const Limit& limit, bool active, double value) noexcept {
    if (!std::isfinite(value) || value < limit.low || value > limit.high) {
        return true;
    }
    if (value >= limit.clear_low && value <= limit.clear_high) {
        return false;
    }
    return active;
}

} // namespace

double limit_reading(std::uint32_t bit, const SensorTick& s) noexcept {
    switch (bit) {
    case LIMIT_BAT_SOC_YELLOW:
    case LIMIT_BAT_SOC_RED:
        return s.battery_soc;
    case LIMIT_BAT_TEMP_YELLOW:
    case LIMIT_BAT_TEMP_RED:
        return s.battery_temp_c;
    case LIMIT_BUS_TEMP_YELLOW:
    case LIMIT_BUS_TEMP_RED:
        return s.bus_temp_c;
    case LIMIT_TANK_TEMP_YELLOW:
    case LIMIT_TANK_TEMP_RED:
        return s.tank_temp_c;
    default:
        return std::numeric_limits<double>::quiet_NaN();
    }
}

LimitMonitor::Change LimitMonitor::update(const SensorTick& s) noexcept {
    const std::uint32_t old = flags_;
    flags_ = 0;
    for (const Limit& limit : LIMITS) {
        if (is_tripped(limit, (old & limit.bit) != 0, limit_reading(limit.bit, s))) {
            flags_ |= limit.bit;
        }
    }
    return {.tripped = flags_ & ~old, .cleared = old & ~flags_};
}

} // namespace kestrel
