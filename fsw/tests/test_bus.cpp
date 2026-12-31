#include "bus.hpp"
#include "check.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <optional>

using namespace kestrel;

namespace {

SensorTick sample_sensor(std::uint64_t tick, std::uint8_t sun_visible = 1,
                         double array_power_w = 200.0) {
    return {
        .tick = tick,
        .utc_s = 1'000.0 + static_cast<double>(tick),
        .x_m = 6'903'137.0,
        .y_m = 0.0,
        .z_m = 0.0,
        .vx_m_s = 0.0,
        .vy_m_s = 7'600.0,
        .vz_m_s = 0.0,
        .lat_deg = 0.0,
        .lon_deg = -0.1,
        .alt_m = 525'000.0,
        .speed_m_s = 7'600.0,
        .sun_visible = sun_visible,
        .array_power_w = array_power_w,
        .battery_soc = 0.8,
        .load_power_w = 60.0,
        .shunted_power_w = 0.0,
        .bus_temp_c = 18.0,
        .battery_temp_c = 10.0,
        .panel_temp_c = 20.0,
        .tank_temp_c = 5.0,
    };
}

/// Step with a tick that must produce a reply.
StepOutput must_step(FlightSoftware& fsw, const SensorTick& sensor) {
    const std::optional<StepOutput> out = fsw.step(sensor);
    check(out.has_value());
    return out.value_or(StepOutput{});
}

std::uint64_t heater_arg(std::uint8_t target, std::uint8_t mode) {
    return (std::uint64_t{target} << 8U) | mode;
}

/// Buffers for the packets a command sends back.
struct Buffers {
    std::array<Housekeeping, 16> hk{};
    std::array<Event, 16> ev{};
};

void resent_tick_returns_saved_reply_without_stepping_twice() {
    FlightSoftware fsw(1'000.0, 1);
    const SensorTick s100 = sample_sensor(100, 0, 0.0);

    const StepOutput first = must_step(fsw, s100);
    const StepOutput retry = must_step(fsw, s100);

    check(first == retry);
    check(fsw.state().steps_executed == 1);
    check(first.hk.in_eclipse == 1);
    check(first.hk.met_s == 100.0);
    check(first.cmd.tick == 100);
}

void stale_old_tick_is_ignored() {
    FlightSoftware fsw(1'000.0, 1);
    check(fsw.step(sample_sensor(100)).has_value());
    check(fsw.step(sample_sensor(101)).has_value());
    check(!fsw.step(sample_sensor(100)).has_value());
    check(fsw.state().steps_executed == 2);
}

void corrupt_tick_number_does_not_silence_later_ticks() {
    FlightSoftware fsw(1'000.0, 1);
    check(fsw.step(sample_sensor(100)).has_value());
    check(!fsw.step(sample_sensor(std::uint64_t{1} << 60U)).has_value());
    check(!fsw.step(sample_sensor(101 + MAX_TICK_JUMP)).has_value());
    check(fsw.step(sample_sensor(101)).has_value());
}

void broken_clock_counts_on_so_stored_data_can_be_downloaded() {
    FlightSoftware fsw(1'000.0, 1);
    (void)fsw.step(sample_sensor(28)); // utc_s = 1028
    SensorTick broken = sample_sensor(30);
    broken.utc_s = std::numeric_limits<double>::quiet_NaN();
    broken.battery_soc = 0.2;
    const StepOutput out = must_step(fsw, broken);
    check(out.hk.utc_s == 1'030.0 && out.hk.met_s == 30.0);

    Buffers dump;
    const Command cmd{.cmd_id = CMD_DUMP_STORED, .arg_f64 = 1'030.0};
    const CommandResult result = fsw.handle_command(cmd, dump.hk, dump.ev);
    check(result.hk_count == 1 && result.event_count == 1);
    check(dump.ev[0].event_id == EVENT_LIMIT_YELLOW);
}

void sunlit_even_when_deck_power_is_zero_near_horizon() {
    FlightSoftware fsw(1'000.0, 1);
    const StepOutput out = must_step(fsw, sample_sensor(1, 1, 0.0));
    check(out.hk.in_eclipse == 0);
    check(std::abs(out.hk.period_s - 5'707.6) < 2.0);
}

void polar_geodetic_altitude_does_not_inflate_period() {
    SensorTick s_pole = sample_sensor(1);
    s_pole.lat_deg = 90.0;
    s_pole.alt_m = 525'000.0 + (R_EARTH * WGS84_F);

    FlightSoftware fsw(1'000.0, 1);
    check(std::abs(must_step(fsw, s_pole).hk.period_s - 5'707.6) < 1.0);
}

struct OrbitPoint {
    std::uint64_t tick;
    double utc_s;
    double lat_deg;
    double alt_m;
};

SensorTick at(const OrbitPoint& point) {
    SensorTick s = sample_sensor(point.tick);
    s.utc_s = point.utc_s;
    s.lat_deg = point.lat_deg;
    s.alt_m = point.alt_m;
    return s;
}

void period_locks_onto_measured_ascending_node_crossings() {
    FlightSoftware fsw(0.0, 1);
    StepOutput out;
    for (const OrbitPoint& point : {OrbitPoint{1, 9.0, -0.5, 525'000.0},
                                    {2, 11.0, 0.5, 525'000.0},
                                    {3, 5'709.0, -0.5, 525'000.0},
                                    {4, 5'711.0, 0.5, 525'000.0}}) {
        out = must_step(fsw, at(point));
    }
    check(std::abs(out.hk.period_s - 5'700.0) < 1e-6);
}

void orbit_number_at_day_365_only_increments_by_one_at_ascending_nodes() {
    const double day_365_s = 365.0 * 86'400.0;
    FlightSoftware fsw(0.0, 5'520);
    std::uint32_t prev_orbit = 5'520;

    for (const OrbitPoint& point : {OrbitPoint{1, day_365_s, -1.0, 524'000.0},
                                    {2, day_365_s + 20.0, 1.0, 526'000.0},
                                    {3, day_365_s + 1'500.0, 80.0, 545'000.0},
                                    {4, day_365_s + 3'000.0, -1.0, 524'500.0},
                                    {5, day_365_s + 5'710.0, -0.5, 525'500.0},
                                    {6, day_365_s + 5'720.0, 0.5, 525'000.0}}) {
        const std::uint32_t orbit = must_step(fsw, at(point)).hk.orbit_num;
        check(orbit == prev_orbit || orbit == prev_orbit + 1);
        prev_orbit = orbit;
    }
    check(prev_orbit == 5'522);
}

struct HeaterPoint {
    std::uint64_t tick;
    double temp_c;
    std::uint8_t expected_on;
};

void battery_heater_hysteresis_turns_on_at_5_off_at_8_without_warning() {
    FlightSoftware fsw(0.0, 1);
    for (const HeaterPoint& point : {HeaterPoint{1, 6.5, 0},
                                     {2, 4.9, 1}, // normal heater on -> no yellow warning
                                     {3, 6.5, 1},
                                     {4, 7.9, 1},
                                     {5, 8.0, 0},
                                     {6, 6.0, 0}}) {
        SensorTick s = sample_sensor(point.tick);
        s.battery_temp_c = point.temp_c;
        const StepOutput out = must_step(fsw, s);
        check(out.cmd.battery_heater_on == point.expected_on);
        check(out.hk.battery_heater_on == point.expected_on);
        check(out.hk.limit_flags == 0);
    }
}

void tank_heater_hysteresis_turns_on_at_minus_5_off_at_minus_2_without_warning() {
    FlightSoftware fsw(0.0, 1);
    for (const HeaterPoint& point :
         {HeaterPoint{1, -3.0, 0}, {2, -5.1, 1}, {3, -3.5, 1}, {4, -2.0, 0}, {5, -4.0, 0}}) {
        SensorTick s = sample_sensor(point.tick);
        s.tank_temp_c = point.temp_c;
        const StepOutput out = must_step(fsw, s);
        check(out.cmd.tank_heater_on == point.expected_on);
        check(out.hk.limit_flags == 0);
    }
}

void radio_band_edges_emit_events_without_firing_on_first_tick() {
    FlightSoftware fsw(1'000.0, 1);

    // Starting mid-pass must not emit spurious ON events on tick 1
    SensorTick s = sample_sensor(1);
    s.s_band_on = 1;
    s.x_band_on = 1;
    const StepOutput first = must_step(fsw, s);
    check(first.events.len() == 1 && first.events.events()[0].event_id == EVENT_FSW_STARTED);

    // Holding steady emits nothing
    s.tick = 2;
    check(must_step(fsw, s).events.len() == 0);

    // X-band drops below 10 deg while S-band stays up
    s.tick = 3;
    s.x_band_on = 0;
    const StepOutput x_off = must_step(fsw, s);
    check(x_off.events.len() == 1);
    check(x_off.events.events()[0].event_id == EVENT_X_BAND_OFF);
    check(x_off.events.events()[0].severity == SEV_INFO);
    check(x_off.events.events()[0].value == 0.0);

    // S-band drops below 5 deg
    s.tick = 4;
    s.s_band_on = 0;
    const StepOutput s_off = must_step(fsw, s);
    check(s_off.events.len() == 1 && s_off.events.events()[0].event_id == EVENT_S_BAND_OFF);

    // Next pass: S-band rises first, then X-band
    s.tick = 5;
    s.s_band_on = 1;
    const StepOutput s_on = must_step(fsw, s);
    check(s_on.events.len() == 1 && s_on.events.events()[0].event_id == EVENT_S_BAND_ON);

    s.tick = 6;
    s.x_band_on = 1;
    const StepOutput x_on = must_step(fsw, s);
    check(x_on.events.len() == 1 && x_on.events.events()[0].event_id == EVENT_X_BAND_ON);
}

void duplicate_tick_does_not_retrigger_heater_or_duplicate_events() {
    FlightSoftware fsw(0.0, 1);
    SensorTick cold = sample_sensor(10, 0, 0.0);
    cold.battery_temp_c = 4.5;

    const StepOutput first = must_step(fsw, cold);
    const std::size_t log_len_after_first = fsw.state().event_log.len();
    check(first.cmd.battery_heater_on == 1);
    check(first.events.len() == 2); // FSW_STARTED + BAT_HEATER_ON

    check(must_step(fsw, cold) == first);
    check(fsw.state().event_log.len() == log_len_after_first);
}

void limit_flags_do_not_flicker_near_boundary() {
    FlightSoftware fsw(0.0, 1);

    // Trip battery temp yellow (< 3.0 C)
    SensorTick s = sample_sensor(1);
    s.battery_temp_c = 2.9;
    check((must_step(fsw, s).hk.limit_flags & LIMIT_BAT_TEMP_YELLOW) != 0);

    // Hover at 3.2 C (inside 0.5 C deadband): stays set, no clear event
    s = sample_sensor(2);
    s.battery_temp_c = 3.2;
    const StepOutput hover = must_step(fsw, s);
    check((hover.hk.limit_flags & LIMIT_BAT_TEMP_YELLOW) != 0);
    check(hover.events.len() == 0);

    // Clear once above 3.5 C
    s = sample_sensor(3);
    s.battery_temp_c = 3.6;
    const StepOutput clear = must_step(fsw, s);
    check((clear.hk.limit_flags & LIMIT_BAT_TEMP_YELLOW) == 0);
    check(clear.events.events()[0].event_id == EVENT_LIMIT_CLEARED);
}

void red_and_high_temperature_limits_trip_and_emit_alarms() {
    FlightSoftware fsw(0.0, 1);
    SensorTick hot = sample_sensor(1);
    hot.battery_soc = 0.12; // red (< 0.15)
    hot.bus_temp_c = 52.0;  // too hot red (> 50 C)

    const StepOutput out = must_step(fsw, hot);
    check((out.hk.limit_flags & LIMIT_BAT_SOC_RED) != 0);
    check((out.hk.limit_flags & LIMIT_BUS_TEMP_RED) != 0);

    // One event per limit, each with the reading that crossed it, highest bit first
    const auto events = out.events.events();
    check(events.size() == 5); // FSW_STARTED, bus red + yellow, charge red + yellow
    check(events[1].event_id == EVENT_LIMIT_RED && events[1].limit == LIMIT_BUS_TEMP_RED);
    check(events[1].value == 52.0);
    check(events[2].event_id == EVENT_LIMIT_YELLOW && events[2].limit == LIMIT_BUS_TEMP_YELLOW);
    check(events[3].event_id == EVENT_LIMIT_RED && events[3].limit == LIMIT_BAT_SOC_RED);
    check(events[3].value == 0.12);
}

void non_finite_sensor_reading_trips_red_limit() {
    const double nan = std::numeric_limits<double>::quiet_NaN();
    FlightSoftware fsw(0.0, 1);
    SensorTick broken = sample_sensor(1);
    broken.battery_soc = nan;
    broken.battery_temp_c = nan;
    broken.bus_temp_c = nan;
    broken.tank_temp_c = nan;

    const StepOutput out = must_step(fsw, broken);
    check((out.hk.limit_flags & LIMIT_BAT_SOC_RED) != 0);
    check((out.hk.limit_flags & LIMIT_BAT_TEMP_RED) != 0);
    check(out.events.len() == 9); // FSW_STARTED + every limit reported, none dropped
}

void busiest_tick_reports_every_event() {
    FlightSoftware nominal(0.0, 1);
    SensorTick s = sample_sensor(1);
    s.battery_soc = 0.9;
    (void)must_step(nominal, s);

    // Restart, eclipse, both bands, all eight limits and both heaters in the same second
    FlightSoftware fsw(nominal.state());
    fsw.arm_restored_event(60.0);
    s.tick = 2;
    s.sun_visible = 0;
    s.s_band_on = 1;
    s.x_band_on = 1;
    s.battery_soc = 0.01;
    s.bus_temp_c = -90.0;
    s.battery_temp_c = -60.0;
    s.tank_temp_c = -60.0;
    const StepOutput out = must_step(fsw, s);
    check(out.events.len() == 14);
    check(out.hk.event_count == 14);
    check(out.events.events()[0].event_id == EVENT_FSW_RESTORED);
    check(out.events.events()[13].event_id == EVENT_TANK_HEATER_ON); // the last one pushed
}

void every_event_gets_its_own_number() {
    FlightSoftware fsw(0.0, 1);
    (void)fsw.step(sample_sensor(1)); // FSW_STARTED
    std::array<Event, 1> out{};
    const Command first{.seq_id = 1, .cmd_id = CMD_PING};
    const Command second{.seq_id = 2, .cmd_id = CMD_PING};
    (void)fsw.handle_command(first, {}, out);
    (void)fsw.handle_command(first, {}, out); // a resend is not another event
    (void)fsw.handle_command(second, {}, out);
    (void)fsw.step(sample_sensor(2, 0)); // eclipse

    std::uint32_t num = 1;
    for (const Event& ev : fsw.state().event_log.events()) {
        check(ev.num == num);
        num += 1;
    }
    check(num >= 5);
}

void corrupt_first_tick_is_ignored() {
    FlightSoftware fsw(0.0, 1);
    check(!fsw.step(sample_sensor(std::uint64_t{1} << 63U)));
    check(fsw.step(sample_sensor(1)).has_value());
}

void event_log_has_fixed_capacity_and_wraps() {
    FlightSoftware fsw(0.0, 1);
    for (std::uint64_t tick = 1; tick <= 200; ++tick) {
        (void)fsw.step(sample_sensor(tick, tick % 2 == 0 ? 1 : 0));
    }
    check(fsw.state().event_log.len() == EVENT_LOG_CAP);
}

void recorder_frames_count_up_on_the_stride_and_stop_at_capacity() {
    FlightSoftware fsw(0.0, 1);
    check(must_step(fsw, sample_sensor(0)).hk.recorder_frames == 1);
    check(must_step(fsw, sample_sensor(15)).hk.recorder_frames == 1);
    for (std::uint64_t i = 1; i < 520; ++i) {
        const StepOutput out = must_step(fsw, sample_sensor(i * 30));
        check(out.hk.recorder_frames == std::min<std::uint64_t>(i + 1, RECORDER_CAP));
    }
}

void recorder_stores_on_stride_and_dump_stored_returns_chronological_data() {
    FlightSoftware fsw(1'000.0, 1);
    for (std::uint64_t tick = 0; tick <= 90; ++tick) {
        (void)fsw.step(sample_sensor(tick, tick < 45 ? 1 : 0));
    }
    check(fsw.state().recorder.len() == 4); // ticks 0, 30, 60, 90 on the 30 s stride

    Buffers out;
    // ticks >= 30 -> 30, 60, 90 (3 frames) + eclipse event at tick 45
    Command dump{.seq_id = 5, .cmd_id = CMD_DUMP_STORED, .arg_u64 = 0, .arg_f64 = 1'030.0};
    const CommandResult result = fsw.handle_command(dump, out.hk, out.ev);
    check(result.ack.status == ACK_OK && result.ack.value == 4.0);
    check(result.hk_count == 3);
    check(out.hk[0].tick == 30 && out.hk[1].tick == 60 && out.hk[2].tick == 90);
    check(result.event_count == 1);
    check(out.ev[0].event_id == EVENT_ECLIPSE_ENTER);

    dump.arg_u64 = 1; // later pages leave the events out
    check(fsw.handle_command(dump, out.hk, out.ev).event_count == 0);
}

void ping_time_sync_and_unknown_commands_return_proper_acks() {
    FlightSoftware fsw(1'000.0, 1);
    (void)fsw.step(sample_sensor(10)); // utc_s = 1010.0
    Buffers out;

    const Command ping{.seq_id = 1, .cmd_id = CMD_PING};
    check(fsw.handle_command(ping, out.hk, out.ev).ack.status == ACK_OK);

    // +5 ms ahead
    const Command sync{.seq_id = 2, .cmd_id = CMD_TIME_SYNC, .arg_u64 = 0, .arg_f64 = 1'010.005};
    const CommandAck ack_sync = fsw.handle_command(sync, out.hk, out.ev).ack;
    check(ack_sync.status == ACK_OK);
    check(std::abs(ack_sync.value - 5.0) < 1e-6);

    const Command unknown{.seq_id = 3, .cmd_id = 999};
    const CommandResult result = fsw.handle_command(unknown, out.hk, out.ev);
    check(result.ack.status == ACK_UNKNOWN);
    check(result.event_count == 1);
    check(out.ev[0].event_id == EVENT_CMD_REJECTED);
}

void set_heater_override_expires_yields_to_red_limit_and_deduplicates() {
    FlightSoftware fsw(1'000.0, 1);
    Buffers out;

    // Force battery heater OFF for 3 ticks even though temp is 4 C (below 5 C hysteresis)
    Command cmd{.seq_id = 10,
                .cmd_id = CMD_SET_HEATER,
                .arg_u64 = heater_arg(HEATER_TARGET_BATTERY, HEATER_MODE_OFF),
                .arg_f64 = 3.0};
    const CommandResult first = fsw.handle_command(cmd, out.hk, out.ev);
    check(first.ack.status == ACK_OK);
    check(first.ack.value == 3.0);
    check(first.event_count == 1);
    check(out.ev[0].event_id == EVENT_CMD_RECEIVED);

    // Resent command with same seq_id returns cached ack and emits no duplicate event
    const CommandResult resent = fsw.handle_command(cmd, out.hk, out.ev);
    check(resent.ack == first.ack);
    check(resent.event_count == 0);

    SensorTick s = sample_sensor(1);
    s.battery_temp_c = 4.0;
    for (s.tick = 1; s.tick <= 3; ++s.tick) {
        check(must_step(fsw, s).cmd.battery_heater_on == 0);
    }
    // Tick 4: override expired -> returns to Auto and turns heater ON at 4 C
    check(must_step(fsw, s).cmd.battery_heater_on == 1);

    // Force battery heater OFF again, then hit red cold limit (< 0 C): red limit wins
    cmd.seq_id = 11;
    cmd.arg_f64 = 600.0;
    check(fsw.handle_command(cmd, out.hk, out.ev).ack.status == ACK_OK);
    s.tick = 5;
    s.battery_temp_c = -1.0;
    const StepOutput red = must_step(fsw, s);
    check(red.cmd.battery_heater_on == 1);
    check(red.hk.battery_heater_mode == HEATER_MODE_AUTO);

    // Requesting an override while the red limit is active must be rejected immediately
    cmd.seq_id = 12;
    cmd.arg_f64 = 60.0;
    check(fsw.handle_command(cmd, out.hk, out.ev).ack.status == ACK_REJECTED);
}

void set_heater_rejects_bad_durations_targets_and_modes() {
    FlightSoftware fsw(1'000.0, 1);
    Buffers out;
    const std::uint64_t tank_on = heater_arg(HEATER_TARGET_TANK, HEATER_MODE_ON);
    const auto send = [&](std::uint64_t arg_u64, double arg_f64) {
        const Command cmd{
            .seq_id = 0, .cmd_id = CMD_SET_HEATER, .arg_u64 = arg_u64, .arg_f64 = arg_f64};
        return fsw.handle_command(cmd, out.hk, out.ev).ack;
    };

    // Sub-second duration (< 1 s) must be rejected instead of rounding to 0
    check(send(tank_on, 0.3).status == ACK_REJECTED);
    check(send(tank_on, -1.0).status == ACK_REJECTED);
    check(send(tank_on, 86'401.0).status == ACK_REJECTED);
    check(send(tank_on, std::numeric_limits<double>::quiet_NaN()).status == ACK_REJECTED);
    check(send(heater_arg(2, HEATER_MODE_ON), 60.0).status == ACK_REJECTED);
    check(send(heater_arg(HEATER_TARGET_TANK, 3), 60.0).status == ACK_REJECTED);
    check(send(tank_on | (std::uint64_t{1} << 16U), 60.0).status == ACK_REJECTED);

    check(send(tank_on, 0.0).value == DEFAULT_OVERRIDE_TICKS);
    check(send(tank_on, 2.5).value == 3.0); // rounds half away from zero
    check(send(tank_on, 86'400.0).value == MAX_OVERRIDE_TICKS);
    check(send(heater_arg(HEATER_TARGET_TANK, HEATER_MODE_AUTO), 60.0).value == 0.0);
}

void clear_recorder_resets_stored_frames_and_is_idempotent() {
    FlightSoftware fsw(1'000.0, 1);
    for (const std::uint64_t tick : {0U, 30U, 60U}) {
        (void)fsw.step(sample_sensor(tick));
    }
    check(fsw.state().recorder.len() == 3);

    Buffers out;
    const Command clear_cmd{.seq_id = 20, .cmd_id = CMD_CLEAR_RECORDER};
    const CommandResult first = fsw.handle_command(clear_cmd, out.hk, out.ev);
    check(first.ack.status == ACK_OK);
    check(first.ack.value == 3.0);
    check(first.event_count == 1);
    check(fsw.state().recorder.len() == 0);

    // Other commands and a new frame, then a late resend of CLEAR_RECORDER must not clear it
    for (std::uint32_t seq_id = 21; seq_id < 20 + RECENT_ACKS; ++seq_id) {
        (void)fsw.handle_command({.seq_id = seq_id, .cmd_id = CMD_PING}, out.hk, out.ev);
    }
    (void)fsw.step(sample_sensor(90));
    check(fsw.state().recorder.len() == 1);
    const CommandResult resent = fsw.handle_command(clear_cmd, out.hk, out.ev);
    check(resent.ack == first.ack);
    check(resent.event_count == 0);
    check(fsw.state().recorder.len() == 1);
}

} // namespace

int main() {
    resent_tick_returns_saved_reply_without_stepping_twice();
    stale_old_tick_is_ignored();
    corrupt_tick_number_does_not_silence_later_ticks();
    broken_clock_counts_on_so_stored_data_can_be_downloaded();
    sunlit_even_when_deck_power_is_zero_near_horizon();
    polar_geodetic_altitude_does_not_inflate_period();
    period_locks_onto_measured_ascending_node_crossings();
    orbit_number_at_day_365_only_increments_by_one_at_ascending_nodes();
    battery_heater_hysteresis_turns_on_at_5_off_at_8_without_warning();
    tank_heater_hysteresis_turns_on_at_minus_5_off_at_minus_2_without_warning();
    radio_band_edges_emit_events_without_firing_on_first_tick();
    duplicate_tick_does_not_retrigger_heater_or_duplicate_events();
    limit_flags_do_not_flicker_near_boundary();
    red_and_high_temperature_limits_trip_and_emit_alarms();
    non_finite_sensor_reading_trips_red_limit();
    busiest_tick_reports_every_event();
    every_event_gets_its_own_number();
    corrupt_first_tick_is_ignored();
    event_log_has_fixed_capacity_and_wraps();
    recorder_frames_count_up_on_the_stride_and_stop_at_capacity();
    recorder_stores_on_stride_and_dump_stored_returns_chronological_data();
    ping_time_sync_and_unknown_commands_return_proper_acks();
    set_heater_override_expires_yields_to_red_limit_and_deduplicates();
    set_heater_rejects_bad_durations_targets_and_modes();
    clear_recorder_resets_stored_frames_and_is_idempotent();
}
