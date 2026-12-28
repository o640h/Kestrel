#include "orbit.hpp"

#include <algorithm>
#include <cmath>
#include <numbers>

namespace kestrel {

namespace {

constexpr double WGS84_E2 = WGS84_F * (2.0 - WGS84_F);
constexpr double TAU = 2.0 * std::numbers::pi;
constexpr double RAD_PER_DEG = std::numbers::pi / 180.0;

} // namespace

double geocentric_radius(double lat_deg, double alt_m) noexcept {
    const double lat = lat_deg * RAD_PER_DEG;
    const double sin_lat = std::sin(lat);
    const double cos_lat = std::cos(lat);
    const double n = R_EARTH / std::sqrt(1.0 - (WGS84_E2 * sin_lat * sin_lat));
    const double p = (n + alt_m) * cos_lat;
    const double z = ((n * (1.0 - WGS84_E2)) + alt_m) * sin_lat;
    return std::hypot(p, z);
}

OrbitTracker::OrbitTracker(std::uint32_t start_orbit) noexcept
    : OrbitTracker(OrbitSnapshot{.orbit_num = start_orbit}) {}

OrbitTracker::OrbitTracker(const OrbitSnapshot& saved) noexcept : state_(saved) {
    state_.orbit_num = std::max(state_.orbit_num, std::uint32_t{1});
}

OrbitReading OrbitTracker::update(double utc_s, double lat_deg, double alt_m) noexcept {
    const bool readable = std::isfinite(lat_deg);
    if (readable && state_.prev_sample && state_.prev_sample->lat_deg < 0.0 && lat_deg >= 0.0) {
        const auto [prev_utc, prev_lat] = *state_.prev_sample;
        state_.orbit_num += 1;
        const double frac = -prev_lat / (lat_deg - prev_lat);
        const double crossing_s = prev_utc + (frac * (utc_s - prev_utc));
        if (state_.last_asc_node_s) {
            state_.measured_period_s = crossing_s - *state_.last_asc_node_s;
        }
        state_.last_asc_node_s = crossing_s;
    }
    if (readable) {
        state_.prev_sample = OrbitSample{.utc_s = utc_s, .lat_deg = lat_deg};
    }

    if (state_.measured_period_s) {
        return {.orbit_num = state_.orbit_num, .period_s = *state_.measured_period_s};
    }
    const double r = geocentric_radius(lat_deg, alt_m);
    return {.orbit_num = state_.orbit_num, .period_s = TAU * std::sqrt(r * r * r / MU_EARTH)};
}

} // namespace kestrel
