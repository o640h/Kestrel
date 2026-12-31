#pragma once

#include <cstdint>
#include <optional>

namespace kestrel {

inline constexpr double MU_EARTH = 3.986'004'418e14;
inline constexpr double R_EARTH = 6'378'137.0;
inline constexpr double WGS84_F = 1.0 / 298.257'223'563;

/// Convert WGS84 geodetic (lat_deg, alt_m) to true geocentric radius from Earth's centre (m).
[[nodiscard]] double geocentric_radius(double lat_deg, double alt_m) noexcept;

struct OrbitSample {
    double utc_s = 0.0;
    double lat_deg = 0.0;
};

/// Everything the tracker remembers, as saved to disk.
struct OrbitSnapshot {
    std::uint32_t orbit_num = 1;
    std::optional<OrbitSample> prev_sample = std::nullopt;
    std::optional<double> last_asc_node_s = std::nullopt;
    std::optional<double> measured_period_s = std::nullopt;
};

struct OrbitReading {
    std::uint32_t orbit_num = 0;
    double period_s = 0.0;
};

/// Counts orbits and measures the nodal period from northbound equator crossings.
class OrbitTracker {
public:
    explicit OrbitTracker(std::uint32_t start_orbit) noexcept;
    explicit OrbitTracker(const OrbitSnapshot& saved) noexcept;

    /// Update the tracker with the latest position. A broken latitude is skipped, and any
    /// crossings it hid are counted from the next good one.
    OrbitReading update(double utc_s, double lat_deg, double alt_m) noexcept;

    [[nodiscard]] const OrbitSnapshot& snapshot() const noexcept {
        return state_;
    }

private:
    /// Count the crossings hidden while latitude was unreadable, from the time since the last one.
    void count_missed_orbits(double utc_s, double lat_deg, double period_s) noexcept;

    OrbitSnapshot state_;
};

} // namespace kestrel
