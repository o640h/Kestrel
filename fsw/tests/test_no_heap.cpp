// The flight loop must never touch the heap. This replaces the global operators new and delete
// with ones that stop the test if they are called while the loop is running.

#include "check.hpp"
#include "state.hpp"

#include <array>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <new>
#include <optional>

using namespace kestrel;

namespace {

bool heap_forbidden = false;

void refuse_heap_use() noexcept {
    if (heap_forbidden) {
        std::fputs("heap used inside the flight loop\n", stderr);
        std::abort();
    }
}

} // namespace

// NOLINTBEGIN(cppcoreguidelines-no-malloc,cppcoreguidelines-owning-memory)
void* operator new(std::size_t size) {
    refuse_heap_use();
    void* const ptr = std::malloc(size);
    if (ptr == nullptr) {
        std::abort();
    }
    return ptr;
}

void operator delete(void* ptr) noexcept {
    refuse_heap_use();
    std::free(ptr);
}

void operator delete(void* ptr, std::size_t /*size*/) noexcept {
    refuse_heap_use();
    std::free(ptr);
}
// NOLINTEND(cppcoreguidelines-no-malloc,cppcoreguidelines-owning-memory)

int main() {
    static FlightSoftware fsw(1'000.0, 1);
    static std::array<std::uint8_t, STATE_BUF_SIZE> state_buf{};
    static std::array<Housekeeping, DUMP_PAGE_SIZE> hk_out{};
    static std::array<Event, EVENT_LOG_CAP> ev_out{};

    heap_forbidden = true;
    std::uint32_t seq_id = 0;
    // Long enough to wrap both the recorder (512 x 30 ticks) and the event log
    for (std::uint64_t tick = 0; tick < 20'000; ++tick) {
        const double swing = static_cast<double>(tick % 200) - 100.0;
        const SensorTick sensor{.tick = tick,
                                .utc_s = 1'000.0 + static_cast<double>(tick),
                                .lat_deg = swing * 0.8,
                                .alt_m = 525'000.0,
                                .sun_visible = static_cast<std::uint8_t>(tick % 100 < 60 ? 1 : 0),
                                .battery_soc = 0.5 + (swing * 0.005),
                                .bus_temp_c = swing,
                                .battery_temp_c = swing,
                                .tank_temp_c = swing,
                                .s_band_on = static_cast<std::uint8_t>(tick % 90 < 40 ? 1 : 0),
                                .x_band_on = static_cast<std::uint8_t>(tick % 90 < 20 ? 1 : 0)};
        check(fsw.step(sensor).has_value());
        check(fsw.step(sensor).has_value()); // resent tick

        if (tick % 50 == 0) {
            for (std::uint16_t cmd_id = 0; cmd_id <= CMD_CLEAR_RECORDER; ++cmd_id) {
                if (cmd_id == CMD_CLEAR_RECORDER && tick != 10'000) {
                    continue; // once is enough, or the recorder would never fill
                }
                seq_id += 1;
                const Command cmd{.seq_id = seq_id, .cmd_id = cmd_id, .arg_u64 = 0, .arg_f64 = 0.0};
                check(fsw.handle_command(cmd, hk_out, ev_out).ack.seq_id == seq_id);
            }
        }
        if (tick % 1'000 == 0) {
            const std::optional<std::size_t> len = encode_state(fsw, state_buf);
            check(len.has_value());
            check(decode_state(std::span(state_buf).first(len.value_or(0))).has_value());
        }
    }
    check(save_state_atomic(fsw, "test_no_heap.bin", "test_no_heap.bin.tmp", state_buf));
    check(load_state_file("test_no_heap.bin", state_buf).has_value());
    heap_forbidden = false;
    check(std::remove("test_no_heap.bin") == 0);
}
