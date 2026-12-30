#include "check.hpp"
#include "events.hpp"

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <utility>

using namespace kestrel;

namespace {

Event event(std::uint64_t tick, std::uint8_t severity) {
    return {.tick = tick, .utc_s = static_cast<double>(tick), .severity = severity};
}

std::array<Event, EVENT_LOG_CAP> stored(const EventLog& log) {
    std::array<Event, EVENT_LOG_CAP> out{};
    check(log.copy_since(0.0, out) == log.len());
    return out;
}

void routine_events_never_push_out_an_alarm() {
    EventLog log;
    log.push(event(1, SEV_RED));
    for (std::uint64_t tick = 2; tick <= 1'000; ++tick) {
        log.push(event(tick, SEV_INFO));
    }
    const auto out = stored(log);
    check(log.len() == EVENT_LOG_CAP);
    check(out[0] == event(1, SEV_RED));
    check(out[1].tick == 874); // then the 127 newest
    check(std::ranges::is_sorted(out, {}, &Event::tick));
}

void old_alarms_leave_room_for_recent_events() {
    EventLog log;
    for (std::uint64_t tick = 1; tick <= 200; ++tick) {
        log.push(event(tick, SEV_YELLOW));
    }
    for (std::uint64_t tick = 201; tick <= 300; ++tick) {
        log.push(event(tick, SEV_INFO));
    }
    const auto out = stored(log);
    const auto alarms =
        std::ranges::count_if(out, [](const Event& ev) { return ev.severity > SEV_INFO; });
    check(std::cmp_equal(alarms, ALARM_RESERVE));
    check(out[0].tick == 137); // the newest alarms are the ones kept
    check(out[EVENT_LOG_CAP - 1].tick == 300);
}

void yellow_alarms_make_way_before_red_ones() {
    EventLog log;
    log.push(event(1, SEV_RED));
    for (std::uint64_t tick = 2; tick <= 1'000; ++tick) {
        log.push(event(tick, SEV_YELLOW));
    }
    check(stored(log)[0] == event(1, SEV_RED));

    // With nothing but red alarms left, the oldest still makes way for the newest
    for (std::uint64_t tick = 1'001; tick <= 2'000; ++tick) {
        log.push(event(tick, SEV_RED));
    }
    const auto out = stored(log);
    check(out[0].tick == 1'873);
    check(out[EVENT_LOG_CAP - 1].tick == 2'000);
}

void copy_since_filters_by_time_and_stops_when_out_is_full() {
    EventLog log;
    for (std::uint64_t tick = 1; tick <= 10; ++tick) {
        log.push(event(tick, SEV_INFO));
    }
    std::array<Event, 3> out{};
    check(log.copy_since(9.0, out) == 2);
    check(out[0].tick == 9 && out[1].tick == 10);
    check(log.copy_since(4.0, out) == 3);
    check(out[0].tick == 4 && out[2].tick == 6);
    check(log.copy_since(0.0, {}) == 0);
}

void tick_events_share_a_timestamp_and_never_overflow() {
    TickEvents events(7, 1'007.0);
    events.push(EVENT_FSW_STARTED, SEV_INFO, 0.0);
    events.push_limit(EVENT_LIMIT_RED, SEV_RED, LIMIT_BUS_TEMP_RED, 52.0);
    check(events.events()[1] == Event{.tick = 7,
                                      .utc_s = 1'007.0,
                                      .event_id = EVENT_LIMIT_RED,
                                      .severity = SEV_RED,
                                      .limit = LIMIT_BUS_TEMP_RED,
                                      .value = 52.0});
    for (std::size_t i = 0; i < 2 * MAX_EVENTS_PER_TICK; ++i) {
        events.push(EVENT_CMD_RECEIVED, SEV_INFO, 0.0);
    }
    check(events.len() == MAX_EVENTS_PER_TICK);
}

} // namespace

int main() {
    routine_events_never_push_out_an_alarm();
    old_alarms_leave_room_for_recent_events();
    yellow_alarms_make_way_before_red_ones();
    copy_since_filters_by_time_and_stops_when_out_is_full();
    tick_events_share_a_timestamp_and_never_overflow();
}
