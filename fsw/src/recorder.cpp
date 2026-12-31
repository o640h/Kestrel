#include "recorder.hpp"

#include <algorithm>

namespace kestrel {

void TelemetryRecorder::record(const Housekeeping& hk) noexcept {
    if (hk.tick % RECORD_STRIDE_TICKS != 0) {
        return;
    }
    entries_[head_] = hk;
    head_ = (head_ + 1) % RECORDER_CAP;
    len_ = std::min<std::size_t>(len_ + 1, RECORDER_CAP);
}

void TelemetryRecorder::clear() noexcept {
    len_ = 0;
    head_ = 0;
}

std::size_t TelemetryRecorder::copy_since(double since_utc_s,
                                          std::span<Housekeeping> out) const noexcept {
    const std::size_t oldest = len_ == RECORDER_CAP ? head_ : 0;
    std::size_t written = 0;
    for (std::size_t i = 0; i < len_ && written < out.size(); ++i) {
        const Housekeeping& hk = entries_[(oldest + i) % RECORDER_CAP];
        if (hk.utc_s >= since_utc_s) {
            out[written] = hk;
            written += 1;
        }
    }
    return written;
}

std::size_t TelemetryRecorder::len_after(std::uint64_t tick) const noexcept {
    const bool grows = tick % RECORD_STRIDE_TICKS == 0 && len_ < RECORDER_CAP;
    return grows ? len_ + 1 : len_;
}

bool TelemetryRecorder::restore(std::span<const Housekeeping> slots, std::size_t head) noexcept {
    // Until the recorder is full, the next slot to write is the one after the last
    const bool full = slots.size() == RECORDER_CAP;
    if (slots.size() > RECORDER_CAP || head >= RECORDER_CAP || (!full && head != slots.size())) {
        return false;
    }
    std::ranges::copy(slots, entries_.begin());
    len_ = slots.size();
    head_ = head;
    return true;
}

} // namespace kestrel
