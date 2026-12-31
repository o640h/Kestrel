#include "events.hpp"

#include <algorithm>
#include <utility>

namespace kestrel {

namespace {

bool is_alarm(const Event& ev) noexcept {
    return ev.severity > SEV_INFO;
}

bool is_yellow(const Event& ev) noexcept {
    return ev.severity == SEV_YELLOW;
}

} // namespace

void EventLog::push(const Event& ev) noexcept {
    if (len_ == EVENT_LOG_CAP) {
        const auto alarms = std::ranges::count_if(entries_, is_alarm);
        const bool evict_alarm = std::cmp_greater(alarms, ALARM_RESERVE);
        // A full log always holds one: over the reserve there are alarms, under it routine events
        auto* oldest = std::ranges::find(entries_, evict_alarm, is_alarm);
        if (evict_alarm) {
            // Yellow goes before red, so a run of rejected commands cannot push out a red alarm
            auto* const yellow = std::ranges::find_if(entries_, is_yellow);
            oldest = yellow != entries_.end() ? yellow : oldest;
        }
        std::shift_left(oldest, entries_.end(), 1);
        len_ -= 1;
    }
    entries_[len_] = ev;
    len_ += 1;
}

void EventLog::extend(std::span<const Event> events) noexcept {
    for (const Event& ev : events) {
        push(ev);
    }
}

std::size_t EventLog::copy_since(double since_utc_s, std::span<Event> out) const noexcept {
    std::size_t written = 0;
    for (const Event& ev : events()) {
        if (written == out.size()) {
            break;
        }
        if (ev.utc_s >= since_utc_s) {
            out[written] = ev;
            written += 1;
        }
    }
    return written;
}

void TickEvents::push_limit(std::uint16_t event_id, std::uint8_t severity, std::uint32_t limit,
                            double value) noexcept {
    if (len_ == MAX_EVENTS_PER_TICK) {
        return;
    }
    items_[len_] = {.tick = tick_,
                    .utc_s = utc_s_,
                    .event_id = event_id,
                    .severity = severity,
                    .limit = limit,
                    .value = value};
    len_ += 1;
}

void TickEvents::number_from(std::uint32_t first) noexcept {
    for (Event& ev : std::span(items_).first(len_)) {
        ev.num = first;
        first += 1;
    }
}

} // namespace kestrel
