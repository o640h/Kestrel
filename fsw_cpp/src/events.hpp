#pragma once

#include "packets.hpp"

#include <array>
#include <cstddef>
#include <cstdint>
#include <span>

namespace kestrel {

/// Worst case: startup, every limit bit (8), both heaters and an eclipse edge in one second.
inline constexpr std::size_t MAX_EVENTS_PER_TICK = 12;
inline constexpr std::size_t EVENT_LOG_CAP = 64;
/// Alarms may hold on to this much of a full log; the rest always goes to the newest events.
inline constexpr std::size_t ALARM_RESERVE = EVENT_LOG_CAP / 2;

/// Fixed-size onboard event log, oldest first (no heap).
///
/// Once full, routine events make way first, so an eclipse entry cannot push out an alarm. Alarms
/// beyond `ALARM_RESERVE` give up their oldest instead, so old alarms cannot crowd out recent news.
class EventLog {
public:
    void push(const Event& ev) noexcept;
    void extend(std::span<const Event> events) noexcept;

    /// Copy stored events with `utc_s >= since_utc_s` into `out`, oldest first.
    /// Returns the number of events written.
    [[nodiscard]] std::size_t copy_since(double since_utc_s, std::span<Event> out) const noexcept;

    [[nodiscard]] std::size_t len() const noexcept {
        return len_;
    }

    [[nodiscard]] std::span<const Event> events() const noexcept {
        return std::span(entries_).first(len_);
    }

private:
    std::array<Event, EVENT_LOG_CAP> entries_{};
    std::size_t len_ = 0;
};

/// Fixed-size batch of events emitted during a single tick (no heap).
class TickEvents {
public:
    TickEvents() noexcept = default;
    TickEvents(std::uint64_t tick, double utc_s) noexcept : tick_(tick), utc_s_(utc_s) {}

    void push(std::uint16_t event_id, std::uint8_t severity, double value) noexcept {
        push_limit(event_id, severity, 0, value);
    }

    /// An event about one limit: its `LIMIT_*` bit and the reading that crossed it.
    void push_limit(std::uint16_t event_id, std::uint8_t severity, std::uint32_t limit,
                    double value) noexcept;

    [[nodiscard]] std::size_t len() const noexcept {
        return len_;
    }

    [[nodiscard]] std::span<const Event> events() const noexcept {
        return std::span(items_).first(len_);
    }

    [[nodiscard]] std::uint64_t tick() const noexcept {
        return tick_;
    }

    [[nodiscard]] double utc_s() const noexcept {
        return utc_s_;
    }

    bool operator==(const TickEvents&) const = default;

private:
    std::uint64_t tick_ = 0;
    double utc_s_ = 0.0;
    std::array<Event, MAX_EVENTS_PER_TICK> items_{};
    std::size_t len_ = 0;
};

} // namespace kestrel
