#include "check.hpp"
#include "recorder.hpp"

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>

using namespace kestrel;

namespace {

/// Record `count` frames on the stride, starting at tick 0.
void fill(TelemetryRecorder& recorder, std::uint64_t count) {
    for (std::uint64_t i = 0; i < count; ++i) {
        const std::uint64_t tick = i * RECORD_STRIDE_TICKS;
        recorder.record({.tick = tick, .utc_s = static_cast<double>(tick)});
    }
}

void records_only_on_the_stride() {
    TelemetryRecorder recorder;
    for (std::uint64_t tick = 0; tick <= 90; ++tick) {
        const std::size_t expected = recorder.len_after(tick);
        recorder.record({.tick = tick});
        check(recorder.len() == expected);
    }
    check(recorder.len() == 4); // ticks 0, 30, 60, 90
}

void wraps_when_full_and_still_reads_oldest_first() {
    TelemetryRecorder recorder;
    fill(recorder, RECORDER_CAP + 10);
    check(recorder.len() == RECORDER_CAP && recorder.head() == 10);
    check(recorder.len_after(0) == RECORDER_CAP);

    std::array<Housekeeping, RECORDER_CAP> out{};
    check(recorder.copy_since(0.0, out) == RECORDER_CAP);
    check(out[0].tick == 10 * RECORD_STRIDE_TICKS);
    check(std::ranges::is_sorted(out, {}, &Housekeeping::tick));
}

void copy_since_pages_through_the_history() {
    TelemetryRecorder recorder;
    fill(recorder, 10);
    std::array<Housekeeping, 4> page{};
    check(recorder.copy_since(30.0, page) == 4);
    check(page[0].tick == 30 && page[3].tick == 120);
    check(recorder.copy_since(240.0, page) == 2);
}

void clear_empties_and_recording_starts_again() {
    TelemetryRecorder recorder;
    fill(recorder, RECORDER_CAP + 1);
    recorder.clear();
    check(recorder.len() == 0 && recorder.head() == 0);
    fill(recorder, 2);
    check(recorder.len() == 2);
}

void restore_keeps_slot_order_and_refuses_bad_ranges() {
    TelemetryRecorder recorder;
    fill(recorder, RECORDER_CAP + 10);
    TelemetryRecorder copy;
    check(copy.restore(recorder.slots(), recorder.head()));
    check(std::ranges::equal(copy.slots(), recorder.slots()) && copy.head() == recorder.head());

    const std::array<Housekeeping, RECORDER_CAP + 1> too_many{};
    check(!copy.restore(too_many, 0));
    check(!copy.restore({}, RECORDER_CAP));
    check(copy.len() == RECORDER_CAP); // unchanged by the refused calls
}

} // namespace

int main() {
    records_only_on_the_stride();
    wraps_when_full_and_still_reads_oldest_first();
    copy_since_pages_through_the_history();
    clear_empties_and_recording_starts_again();
    restore_keeps_slot_order_and_refuses_bad_ranges();
}
