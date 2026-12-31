#pragma once

#include "bus.hpp"

#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>

namespace kestrel {

/// Big enough for any state (~108 KB at most). The caller keeps one buffer for the whole run.
inline constexpr std::size_t STATE_BUF_SIZE = std::size_t{160} * 1024;

/// Encode the full FlightSoftware state into `buf`: magic header, version, fields, CRC32 trailer.
/// Returns the number of bytes written, or nothing if `buf` is too small.
[[nodiscard]] std::optional<std::size_t> encode_state(const FlightSoftware& fsw,
                                                      std::span<std::uint8_t> buf) noexcept;

/// Decode a saved state, or return nothing on bad magic, version, CRC, length or field values.
[[nodiscard]] std::optional<FlightSoftware>
decode_state(std::span<const std::uint8_t> bytes) noexcept;

/// Write the state to `tmp_path`, flush it to disk, then rename it over `path`, so a crash at any
/// moment leaves either the old save or the new one. Returns false if any step fails.
[[nodiscard]] bool save_state_atomic(const FlightSoftware& fsw, const char* path,
                                     const char* tmp_path, std::span<std::uint8_t> buf) noexcept;

/// Load a saved state from disk using `buf` as scratch. Returns nothing if missing or damaged.
[[nodiscard]] std::optional<FlightSoftware> load_state_file(const char* path,
                                                            std::span<std::uint8_t> buf) noexcept;

} // namespace kestrel
