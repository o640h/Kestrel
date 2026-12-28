#pragma once

#include "packets.hpp"

#include <array>
#include <cstddef>
#include <cstdint>
#include <span>

namespace kestrel {

/// Store one Housekeeping frame every 30 s (~4.2 hours / 2.6 orbits in 512 slots, zero heap).
inline constexpr std::uint64_t RECORD_STRIDE_TICKS = 30;
/// Max Housekeeping frames sent per DUMP_STORED page so UDP socket buffers never overflow.
inline constexpr std::size_t DUMP_PAGE_SIZE = 64;

/// Fixed-size onboard telemetry recorder ring buffer (zero heap allocation).
class TelemetryRecorder {
public:
    /// Record a Housekeeping frame if its tick falls on the recording stride.
    void record(const Housekeeping& hk) noexcept;

    /// Clear all recorded frames (used by CMD_CLEAR_RECORDER).
    void clear() noexcept;

    /// Copy stored frames with `utc_s >= since_utc_s` into `out`, oldest first.
    /// Returns the number of frames written.
    [[nodiscard]] std::size_t copy_since(double since_utc_s,
                                         std::span<Housekeeping> out) const noexcept;

    [[nodiscard]] std::size_t len() const noexcept {
        return len_;
    }

    /// Number of stored frames after `record()` runs for `tick`.
    [[nodiscard]] std::size_t len_after(std::uint64_t tick) const noexcept;

    /// Frames in slot order (not by time once the ring has wrapped), for saving to disk.
    [[nodiscard]] std::span<const Housekeeping> slots() const noexcept {
        return std::span(entries_).first(len_);
    }

    /// The slot the next frame goes into.
    [[nodiscard]] std::size_t head() const noexcept {
        return head_;
    }

    /// Put back saved `slots()` and `head()`. Returns false, changing nothing, if out of range.
    [[nodiscard]] bool restore(std::span<const Housekeeping> slots, std::size_t head) noexcept;

private:
    std::array<Housekeeping, RECORDER_CAP> entries_{};
    std::size_t len_ = 0;
    std::size_t head_ = 0;
};

} // namespace kestrel
