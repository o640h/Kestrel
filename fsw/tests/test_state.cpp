#include "check.hpp"
#include "state.hpp"

#include <array>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <filesystem>
#include <optional>
#include <span>
#include <string>
#include <system_error>
#include <vector>

using namespace kestrel;

namespace {

SensorTick sample_sensor(std::uint64_t tick) {
    const auto t = static_cast<double>(tick);
    return {
        .tick = tick,
        .utc_s = 1'000.0 + t,
        .x_m = 6'903'137.0,
        .vy_m_s = 7'600.0,
        .lat_deg = std::sin(t * 0.06) * 80.0,
        .alt_m = 525'000.0,
        .speed_m_s = 7'600.0,
        .sun_visible = static_cast<std::uint8_t>(tick % 120 < 80 ? 1 : 0),
        .array_power_w = 250.0,
        .battery_soc = 0.9,
        .load_power_w = 60.0,
        .shunted_power_w = 10.0,
        .bus_temp_c = 18.0,
        .battery_temp_c = 4.0,
        .panel_temp_c = 20.0,
        .tank_temp_c = 5.0,
        .s_band_on = static_cast<std::uint8_t>(tick % 90 < 40 ? 1 : 0),
        .x_band_on = static_cast<std::uint8_t>(tick % 90 < 20 ? 1 : 0),
    };
}

std::vector<std::uint8_t> saved_bytes(const FlightSoftware& fsw) {
    std::vector<std::uint8_t> buf(STATE_BUF_SIZE);
    const std::optional<std::size_t> len = encode_state(fsw, buf);
    check(len.has_value());
    buf.resize(len.value_or(0));
    return buf;
}

void encode_decode_round_trip_matches_continuous_run() {
    FlightSoftware continuous(1'000.0, 1);
    FlightSoftware split(1'000.0, 1);
    for (std::uint64_t tick = 1; tick <= 200; ++tick) {
        (void)continuous.step(sample_sensor(tick));
        (void)split.step(sample_sensor(tick));
        if (tick == 100) {
            // Active heater override at save time (50 ticks left)
            const Command cmd{.seq_id = 42,
                              .cmd_id = CMD_SET_HEATER,
                              .arg_u64 =
                                  (std::uint64_t{HEATER_TARGET_BATTERY} << 8U) | HEATER_MODE_OFF,
                              .arg_f64 = 150.0};
            check(continuous.handle_command(cmd, {}, {}).ack.status == ACK_OK);
            check(split.handle_command(cmd, {}, {}).ack.status == ACK_OK);
        }
    }

    std::optional<FlightSoftware> restored = decode_state(saved_bytes(split));
    check(restored.has_value());
    for (std::uint64_t tick = 201; restored && tick <= 400; ++tick) {
        check(continuous.step(sample_sensor(tick)) == restored->step(sample_sensor(tick)));
    }
    // Saving both again compares every field, including the logs
    check(restored && saved_bytes(continuous) == saved_bytes(*restored));
}

void radio_band_edges_survive_a_restart() {
    // `sample_sensor` turns X-band off at tick 200 and S-band off at tick 220
    for (const std::uint64_t saved_at : {199U, 219U}) {
        FlightSoftware fsw(1'000.0, 1);
        for (std::uint64_t tick = 1; tick <= saved_at; ++tick) {
            (void)fsw.step(sample_sensor(tick));
        }
        std::optional<FlightSoftware> restored = decode_state(saved_bytes(fsw));
        check(restored.has_value());
        const auto expected = fsw.step(sample_sensor(saved_at + 1));
        check(expected && expected->events.len() > 0);
        check(restored && restored->step(sample_sensor(saved_at + 1)) == expected);
    }
}

void corrupt_or_truncated_state_is_refused() {
    FlightSoftware fsw(1'000.0, 1);
    (void)fsw.step(sample_sensor(1));
    std::vector<std::uint8_t> bytes = saved_bytes(fsw);
    check(decode_state(bytes).has_value());

    // Truncated at every length
    for (std::size_t len = 0; len < bytes.size(); ++len) {
        check(!decode_state(std::span(bytes).first(len)));
    }
    // Any flipped byte, which includes the magic and the version
    for (std::uint8_t& byte : bytes) {
        byte ^= 0xFFU;
        check(!decode_state(bytes));
        byte ^= 0xFFU;
    }
}

void full_state_fits_the_buffer_and_a_small_one_is_refused() {
    FlightSoftware fsw(1'000.0, 1);
    for (std::uint64_t i = 0; i < RECORDER_CAP + 10U; ++i) {
        SensorTick s = sample_sensor(i * RECORD_STRIDE_TICKS);
        s.sun_visible = i % 2 == 0 ? 1 : 0;
        (void)fsw.step(s);
    }
    check(fsw.state().recorder.len() == RECORDER_CAP);
    check(fsw.state().event_log.len() == EVENT_LOG_CAP);

    const std::vector<std::uint8_t> bytes = saved_bytes(fsw);
    std::vector<std::uint8_t> exact(bytes.size());
    check(encode_state(fsw, exact) == bytes.size());
    check(!encode_state(fsw, std::span(exact).first(bytes.size() - 1)));
    check(!encode_state(fsw, {}));
}

void save_and_load_through_a_file() {
    std::string dir = (std::filesystem::temp_directory_path() / "kestrel-state-XXXXXX").string();
    check(::mkdtemp(dir.data()) != nullptr);
    const std::string path = dir + "/state.bin";
    const std::string tmp_path = path + ".tmp";
    static std::array<std::uint8_t, STATE_BUF_SIZE> buf{};

    FlightSoftware fsw(1'000.0, 1);
    (void)fsw.step(sample_sensor(7));
    check(!load_state_file(path.c_str(), buf));
    check(save_state_atomic(fsw, path.c_str(), tmp_path.c_str(), buf));
    check(!std::filesystem::exists(tmp_path));

    const std::optional<FlightSoftware> loaded = load_state_file(path.c_str(), buf);
    check(loaded && saved_bytes(*loaded) == saved_bytes(fsw));
    check(!save_state_atomic(fsw, path.c_str(), (dir + "/missing/x.tmp").c_str(), buf));

    std::error_code error;
    std::filesystem::remove_all(dir, error);
    check(!error);
}

} // namespace

int main() {
    encode_decode_round_trip_matches_continuous_run();
    radio_band_edges_survive_a_restart();
    corrupt_or_truncated_state_is_refused();
    full_state_fits_the_buffer_and_a_small_one_is_refused();
    save_and_load_through_a_file();
}
