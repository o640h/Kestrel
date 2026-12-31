#include "bus.hpp"

#include <algorithm>
#include <cmath>
#include <utility>

namespace kestrel {

namespace {

constexpr std::uint32_t TOP_BIT = std::uint32_t{1} << 31U;

CommandAck make_ack(const Command& cmd, std::uint8_t status, double value = 0.0) noexcept {
    return {.seq_id = cmd.seq_id, .cmd_id = cmd.cmd_id, .status = status, .value = value};
}

/// How long a heater override lasts in ticks, or nothing if the requested time is out of range.
std::optional<std::uint32_t> override_ticks(HeaterMode mode, double requested_s) noexcept {
    if (mode == HeaterMode::Auto) {
        return 0;
    }
    if (requested_s == 0.0) {
        return DEFAULT_OVERRIDE_TICKS;
    }
    // NaN fails both comparisons, so it is refused too
    if (requested_s >= 1.0 && requested_s <= MAX_OVERRIDE_TICKS) {
        return static_cast<std::uint32_t>(std::round(requested_s));
    }
    return std::nullopt;
}

/// Emit an edge event when a tracked boolean flips from its previous tick, then update it.
void push_edge(TickEvents& events, std::optional<bool>& prev, bool current, std::uint16_t on_event,
               std::uint16_t off_event, double value = 0.0) noexcept {
    if (prev && current != *prev) {
        events.push(current ? on_event : off_event, SEV_INFO, value);
    }
    prev = current;
}

/// One event per changed limit, highest bit first so red comes before the yellow of the same limit.
void push_limit_events(TickEvents& events, const LimitMonitor::Change& change,
                       const SensorTick& sensor) noexcept {
    for (std::uint32_t bit = TOP_BIT; bit != 0; bit >>= 1U) {
        if ((change.tripped & bit) != 0) {
            const bool red = (bit & RED_MASK) != 0;
            events.push_limit(red ? EVENT_LIMIT_RED : EVENT_LIMIT_YELLOW,
                              red ? SEV_RED : SEV_YELLOW, bit, limit_reading(bit, sensor));
        }
    }
    for (std::uint32_t bit = TOP_BIT; bit != 0; bit >>= 1U) {
        if ((change.cleared & bit) != 0) {
            events.push_limit(EVENT_LIMIT_CLEARED, SEV_INFO, bit, limit_reading(bit, sensor));
        }
    }
}

} // namespace

FlightSoftware::FlightSoftware(double epoch_s, std::uint32_t start_orbit) noexcept {
    state_.epoch_s = epoch_s;
    state_.orbit = OrbitTracker(start_orbit);
}

void FlightSoftware::arm_restored_event(double away_s) noexcept {
    if (std::isfinite(away_s) && away_s >= 1.0) {
        pending_restored_away_s_ = away_s;
    }
}

std::optional<std::uint64_t> FlightSoftware::last_tick() const noexcept {
    if (!state_.last_reply) {
        return std::nullopt;
    }
    return state_.last_reply->hk.tick;
}

CommandResult FlightSoftware::handle_command(const Command& cmd, std::span<Housekeeping> hk_out,
                                             std::span<Event> ev_out) noexcept {
    if (cmd.cmd_id == CMD_DUMP_STORED) {
        // Paged dump: at most DUMP_PAGE_SIZE HK frames per request; arg_u64 == 0 includes events
        const auto page = hk_out.first(std::min(hk_out.size(), DUMP_PAGE_SIZE));
        const std::size_t hk_count = state_.recorder.copy_since(cmd.arg_f64, page);
        const std::size_t event_count =
            cmd.arg_u64 == 0 ? state_.event_log.copy_since(cmd.arg_f64, ev_out) : 0;
        return {.ack = make_ack(cmd, ACK_OK, static_cast<double>(hk_count + event_count)),
                .hk_count = hk_count,
                .event_count = event_count};
    }

    if (cmd.seq_id == 0) {
        return {.ack = execute(cmd)}; // unnumbered: never deduplicated or logged
    }

    // Deduplicate resent non-dump commands so side effects and events only happen once
    auto& acks = state_.recent_acks;
    const auto* const seen = std::ranges::find_if(acks, [&](const CommandAck& ack) {
        return ack.seq_id == cmd.seq_id && ack.cmd_id == cmd.cmd_id;
    });
    if (seen != acks.end()) {
        return {.ack = *seen};
    }

    const CommandAck ack = execute(cmd);
    std::ranges::rotate(acks, acks.end() - 1); // brings the oldest to the front, to be replaced
    acks.front() = ack;

    const bool accepted = ack.status == ACK_OK;
    const Event ev{
        .tick = last_tick().value_or(0),
        .utc_s = state_.last_reply ? state_.last_reply->hk.utc_s : state_.epoch_s,
        .event_id = accepted ? EVENT_CMD_RECEIVED : EVENT_CMD_REJECTED,
        .severity = accepted ? SEV_INFO : SEV_YELLOW,
        .limit = 0,
        .value = static_cast<double>(cmd.cmd_id),
        .num = state_.next_event_num,
    };
    state_.next_event_num += 1;
    state_.event_log.push(ev);
    if (ev_out.empty()) {
        return {.ack = ack};
    }
    ev_out[0] = ev;
    return {.ack = ack, .hk_count = 0, .event_count = 1};
}

CommandAck FlightSoftware::execute(const Command& cmd) noexcept {
    switch (cmd.cmd_id) {
    case CMD_PING:
        return make_ack(cmd, ACK_OK);
    case CMD_TIME_SYNC: {
        // Measures ground-vs-onboard clock offset (ms); does not adjust the clock yet
        const double last_utc = state_.last_reply ? state_.last_reply->hk.utc_s : 0.0;
        return make_ack(cmd, ACK_OK, (cmd.arg_f64 - last_utc) * 1'000.0);
    }
    case CMD_SET_HEATER:
        return set_heater(cmd);
    case CMD_CLEAR_RECORDER: {
        const std::size_t cleared = state_.recorder.len();
        state_.recorder.clear();
        return make_ack(cmd, ACK_OK, static_cast<double>(cleared));
    }
    default:
        return make_ack(cmd, ACK_UNKNOWN);
    }
}

CommandAck FlightSoftware::set_heater(const Command& cmd) noexcept {
    // arg_u64 = (target << 8) | mode, with every higher bit zero
    const std::uint64_t target = cmd.arg_u64 >> 8U;
    const auto mode = heater_mode_from(static_cast<std::uint8_t>(cmd.arg_u64 & 0xFFU));
    if (!mode || (target != HEATER_TARGET_BATTERY && target != HEATER_TARGET_TANK)) {
        return make_ack(cmd, ACK_REJECTED);
    }
    const auto ticks = override_ticks(*mode, cmd.arg_f64);
    if (!ticks) {
        return make_ack(cmd, ACK_REJECTED);
    }

    const bool is_battery = target == HEATER_TARGET_BATTERY;
    const std::uint32_t red_limit = is_battery ? LIMIT_BAT_TEMP_RED : LIMIT_TANK_TEMP_RED;
    if (*mode != HeaterMode::Auto && (state_.limits.flags() & red_limit) != 0) {
        return make_ack(cmd, ACK_REJECTED);
    }
    Heater& heater = is_battery ? state_.heaters.battery : state_.heaters.tank;
    heater.set_mode(*mode, *ticks);
    return make_ack(cmd, ACK_OK, *ticks);
}

std::optional<StepOutput> FlightSoftware::step(const SensorTick& sensor) noexcept {
    double utc_s = std::isfinite(sensor.utc_s) ? sensor.utc_s : state_.epoch_s;
    if (state_.last_reply) {
        const Housekeeping& last = state_.last_reply->hk;
        if (sensor.tick == last.tick) {
            return state_.last_reply;
        }
        if (sensor.tick < last.tick || sensor.tick - last.tick > MAX_TICK_JUMP) {
            return std::nullopt;
        }
        // With a broken clock, count on from the last good time so stored data stays downloadable
        if (!std::isfinite(sensor.utc_s)) {
            utc_s = last.utc_s + static_cast<double>(sensor.tick - last.tick);
        }
    } else if (sensor.tick > MAX_FIRST_TICK) {
        return std::nullopt;
    }
    state_.steps_executed += 1;

    const OrbitReading orbit = state_.orbit.update(utc_s, sensor.lat_deg, sensor.alt_m);
    TickEvents events(sensor.tick, utc_s);
    const std::optional<double> away_s = std::exchange(pending_restored_away_s_, std::nullopt);
    if (state_.steps_executed == 1) {
        events.push(EVENT_FSW_STARTED, SEV_INFO, away_s.value_or(0.0));
    } else if (away_s) {
        events.push(EVENT_FSW_RESTORED, SEV_INFO, *away_s);
    }

    // 1. Eclipse and radio link transitions
    const bool eclipsed = sensor.sun_visible == 0;
    push_edge(events, state_.prev_in_eclipse, eclipsed, EVENT_ECLIPSE_ENTER, EVENT_ECLIPSE_EXIT,
              sensor.battery_soc);
    push_edge(events, state_.prev_s_band_on, sensor.s_band_on != 0, EVENT_S_BAND_ON,
              EVENT_S_BAND_OFF);
    push_edge(events, state_.prev_x_band_on, sensor.x_band_on != 0, EVENT_X_BAND_ON,
              EVENT_X_BAND_OFF);

    // 2. Green / yellow / red limit monitors (run before heaters so red limits cancel overrides)
    push_limit_events(events, state_.limits.update(sensor), sensor);

    // 3. Closed-loop hysteresis heaters (with timed manual overrides yielding to red limits)
    const std::uint32_t flags = state_.limits.flags();
    HeaterController& heaters = state_.heaters;
    const auto changed =
        heaters.update(sensor.battery_temp_c, sensor.tank_temp_c, (flags & LIMIT_BAT_TEMP_RED) != 0,
                       (flags & LIMIT_TANK_TEMP_RED) != 0);
    if (changed.battery) {
        events.push(heaters.battery.on ? EVENT_BAT_HEATER_ON : EVENT_BAT_HEATER_OFF, SEV_INFO,
                    sensor.battery_temp_c);
    }
    if (changed.tank) {
        events.push(heaters.tank.on ? EVENT_TANK_HEATER_ON : EVENT_TANK_HEATER_OFF, SEV_INFO,
                    sensor.tank_temp_c);
    }
    events.number_from(state_.next_event_num);
    state_.next_event_num += static_cast<std::uint32_t>(events.len());
    state_.event_log.extend(events.events());

    // 4. Pack reply packets
    const std::uint8_t battery_heater_on = heaters.battery.on ? 1 : 0;
    const std::uint8_t tank_heater_on = heaters.tank.on ? 1 : 0;
    const Housekeeping hk{
        .tick = sensor.tick,
        .utc_s = utc_s,
        .met_s = std::max(utc_s - state_.epoch_s, 0.0),
        .x_m = sensor.x_m,
        .y_m = sensor.y_m,
        .z_m = sensor.z_m,
        .vx_m_s = sensor.vx_m_s,
        .vy_m_s = sensor.vy_m_s,
        .vz_m_s = sensor.vz_m_s,
        .lat_deg = sensor.lat_deg,
        .lon_deg = sensor.lon_deg,
        .alt_m = sensor.alt_m,
        .speed_m_s = sensor.speed_m_s,
        .period_s = orbit.period_s,
        .orbit_num = orbit.orbit_num,
        .in_eclipse = static_cast<std::uint8_t>(eclipsed ? 1 : 0),
        .array_power_w = sensor.array_power_w,
        .battery_soc = sensor.battery_soc,
        .load_power_w = sensor.load_power_w,
        .shunted_power_w = sensor.shunted_power_w,
        .bus_temp_c = sensor.bus_temp_c,
        .battery_temp_c = sensor.battery_temp_c,
        .panel_temp_c = sensor.panel_temp_c,
        .tank_temp_c = sensor.tank_temp_c,
        .battery_heater_on = battery_heater_on,
        .tank_heater_on = tank_heater_on,
        .battery_heater_mode = static_cast<std::uint8_t>(heaters.battery.mode),
        .tank_heater_mode = static_cast<std::uint8_t>(heaters.tank.mode),
        .limit_flags = flags,
        .event_count = static_cast<std::uint8_t>(events.len()),
        .recorder_frames = static_cast<std::uint16_t>(state_.recorder.len_after(sensor.tick)),
    };
    const ActuatorCmd cmd{.tick = sensor.tick,
                          .battery_heater_on = battery_heater_on,
                          .tank_heater_on = tank_heater_on};

    state_.recorder.record(hk);
    state_.last_reply = StepOutput{.hk = hk, .cmd = cmd, .events = events};
    return state_.last_reply;
}

} // namespace kestrel
