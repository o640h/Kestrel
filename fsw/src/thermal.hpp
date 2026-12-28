#pragma once

#include "packets.hpp"

#include <cstdint>
#include <optional>

namespace kestrel {

// Setpoints (deg c) matching missions/spacecraft.toml
inline constexpr double BAT_HEATER_ON_C = 5.0;
inline constexpr double BAT_HEATER_OFF_C = 8.0;
inline constexpr double TANK_HEATER_ON_C = -5.0;
inline constexpr double TANK_HEATER_OFF_C = -2.0;

/// Default manual override duration (30 mins) if ground omits a duration.
inline constexpr std::uint32_t DEFAULT_OVERRIDE_TICKS = 1'800;
/// Maximum allowed manual override duration (24 hours).
inline constexpr std::uint32_t MAX_OVERRIDE_TICKS = 86'400;

enum class HeaterMode : std::uint8_t {
    Auto = HEATER_MODE_AUTO,
    On = HEATER_MODE_ON,
    Off = HEATER_MODE_OFF,
};

/// The mode for a `HEATER_MODE_*` byte from a command or a saved file, if it is a known one.
[[nodiscard]] std::optional<HeaterMode> heater_mode_from(std::uint8_t raw) noexcept;

/// One heater: whether it is on, and any manual override still running.
struct Heater {
    bool on = false;
    HeaterMode mode = HeaterMode::Auto;
    std::uint32_t override_ticks = 0;

    void set_mode(HeaterMode new_mode, std::uint32_t duration_ticks) noexcept;

    /// Step once from the latest temperature: on below `on_c`, off from `off_c` or if the reading
    /// is broken, else unchanged. Returns true if the heater switched, so the caller can log an
    /// event.
    bool update(double temp_c, double on_c, double off_c, bool red_limit_active) noexcept;
};

/// Closed-loop on/off hysteresis controller for battery & tank heaters,
/// with timed manual overrides that yield to red temperature limits.
struct HeaterController {
    Heater battery;
    Heater tank;

    struct Changed {
        bool battery = false;
        bool tank = false;
    };

    /// Update both heaters from the latest temperatures and red-limit flags.
    Changed update(double battery_temp_c, double tank_temp_c, bool battery_red_limit,
                   bool tank_red_limit) noexcept;
};

} // namespace kestrel
