#include "orbit.hpp"

#include <algorithm>
#include <cmath>
#include <numbers>

namespace kestrel {

namespace {

constexpr double WGS84_E2 = WGS84_F * (2.0 - WGS84_F);
constexpr double TAU = 2.0 * std::numbers::pi;
constexpr double RAD_PER_DEG = std::numbers::pi / 180.0;

/// Longest latitude outage to count orbits across. Anything longer is a broken clock.
constexpr double MAX_OUTAGE_S = 1e7;
/// How far, in orbits, the estimated phase may be out when it is checked against the hemisphere.
constexpr double PHASE_MARGIN = 0.02;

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
    const double r = geocentric_radius(lat_deg, alt_m);
    const double expected_period_s =
        state_.measured_period_s.value_or(TAU * std::sqrt(r * r * r / MU_EARTH));

    if (!readable && state_.last_asc_node_s) {
        state_.prev_sample = std::nullopt; // the next good reading catches up by time instead
    } else if (readable && !state_.prev_sample) {
        count_missed_orbits(utc_s, lat_deg, expected_period_s);
    }
    if (readable && state_.prev_sample && state_.prev_sample->lat_deg < 0.0 && lat_deg >= 0.0) {
        const auto [prev_utc, prev_lat] = *state_.prev_sample;
        state_.orbit_num += 1;
        const double frac = -prev_lat / (lat_deg - prev_lat);
        const double crossing_s = prev_utc + (frac * (utc_s - prev_utc));
        // A clock that stepped back or jumped cannot measure a period
        const double since_last_s = crossing_s - state_.last_asc_node_s.value_or(crossing_s);
        if (since_last_s > 0.5 * expected_period_s && since_last_s < 1.5 * expected_period_s) {
            state_.measured_period_s = since_last_s;
        }
        state_.last_asc_node_s = crossing_s;
    }
    if (readable) {
        state_.prev_sample = OrbitSample{.utc_s = utc_s, .lat_deg = lat_deg};
    }

    return {.orbit_num = state_.orbit_num,
            .period_s = state_.measured_period_s.value_or(expected_period_s)};
}

void OrbitTracker::count_missed_orbits(double utc_s, double lat_deg, double period_s) noexcept {
    if (!state_.last_asc_node_s || !std::isfinite(period_s)) {
        return; // nothing to count from, as on the very first tick
    }
    const double since_node_s = utc_s - *state_.last_asc_node_s;
    if (since_node_s <= 0.0 || since_node_s >= MAX_OUTAGE_S) {
        return;
    }
    // North of the equator a crossing has just happened, and south of it one is still to come
    const double margin = lat_deg >= 0.0 ? PHASE_MARGIN : -PHASE_MARGIN;
    const double missed = std::max(std::floor((since_node_s / period_s) + margin), 0.0);
    state_.orbit_num += static_cast<std::uint32_t>(missed);
    state_.last_asc_node_s = *state_.last_asc_node_s + (missed * period_s);
}

} // namespace kestrel
