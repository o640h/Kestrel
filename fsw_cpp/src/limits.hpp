#pragma once

#include "packets.hpp"

#include <cstdint>

namespace kestrel {

inline constexpr std::uint32_t YELLOW_MASK =
    LIMIT_BAT_SOC_YELLOW | LIMIT_BAT_TEMP_YELLOW | LIMIT_BUS_TEMP_YELLOW | LIMIT_TANK_TEMP_YELLOW;
inline constexpr std::uint32_t RED_MASK =
    LIMIT_BAT_SOC_RED | LIMIT_BAT_TEMP_RED | LIMIT_BUS_TEMP_RED | LIMIT_TANK_TEMP_RED;

/// The reading that a `LIMIT_*` bit watches.
[[nodiscard]] double limit_reading(std::uint32_t bit, const SensorTick& s) noexcept;

/// Tracks green/yellow/red limit flags with deadband so boundary readings don't flicker.
class LimitMonitor {
public:
    struct Change {
        std::uint32_t tripped = 0;
        std::uint32_t cleared = 0;
    };

    LimitMonitor() noexcept = default;
    explicit LimitMonitor(std::uint32_t saved_flags) noexcept : flags_(saved_flags) {}

    [[nodiscard]] std::uint32_t flags() const noexcept {
        return flags_;
    }

    /// Evaluate all limits for one SensorTick. Returns the bits that changed.
    Change update(const SensorTick& s) noexcept;

private:
    std::uint32_t flags_ = 0;
};

} // namespace kestrel
