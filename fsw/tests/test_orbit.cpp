#include "check.hpp"
#include "orbit.hpp"

#include <cmath>
#include <cstdint>
#include <limits>

using namespace kestrel;

namespace {

void geocentric_radius_matches_wgs84_at_equator_and_pole() {
    check(std::abs(geocentric_radius(0.0, 0.0) - 6'378'137.0) < 1e-6);
    check(std::abs(geocentric_radius(90.0, 0.0) - 6'356'752.314'245) < 1e-3);
    check(std::abs(geocentric_radius(-90.0, 1'000.0) - 6'357'752.314'245) < 1e-3);
}

void period_falls_back_to_kepler_then_locks_onto_measured_crossings() {
    OrbitTracker tracker(1);
    // Before two ascending nodes are seen, the period comes from the current radius
    check(std::abs(tracker.update(9.0, -0.5, 525'000.0).period_s - 5'707.6) < 2.0);
    check(tracker.update(11.0, 0.5, 525'000.0).orbit_num == 2);
    (void)tracker.update(5'709.0, -0.5, 525'000.0);
    const OrbitReading second = tracker.update(5'711.0, 0.5, 525'000.0);
    check(second.orbit_num == 3);
    check(std::abs(second.period_s - 5'700.0) < 1e-6);
}

void broken_latitude_at_the_crossing_does_not_lose_an_orbit() {
    OrbitTracker tracker(1);
    (void)tracker.update(9.0, -0.5, 525'000.0);
    check(tracker.update(10.0, std::numeric_limits<double>::quiet_NaN(), 525'000.0).orbit_num == 1);
    check(tracker.update(11.0, 0.5, 525'000.0).orbit_num == 2);
}

void southbound_crossing_does_not_count_an_orbit() {
    OrbitTracker tracker(7);
    (void)tracker.update(0.0, 0.5, 525'000.0);
    check(tracker.update(20.0, -0.5, 525'000.0).orbit_num == 7);
}

void orbit_zero_starts_at_one_and_a_snapshot_restores_everything() {
    check(OrbitTracker(std::uint32_t{0}).snapshot().orbit_num == 1);

    OrbitTracker tracker(1);
    (void)tracker.update(9.0, -0.5, 525'000.0);
    (void)tracker.update(11.0, 0.5, 525'000.0);
    OrbitTracker restored(tracker.snapshot());
    (void)tracker.update(5'709.0, -0.5, 525'000.0);
    (void)restored.update(5'709.0, -0.5, 525'000.0);
    const OrbitReading a = tracker.update(5'711.0, 0.5, 525'000.0);
    const OrbitReading b = restored.update(5'711.0, 0.5, 525'000.0);
    check(a.orbit_num == b.orbit_num && a.period_s == b.period_s);
}

} // namespace

int main() {
    geocentric_radius_matches_wgs84_at_equator_and_pole();
    period_falls_back_to_kepler_then_locks_onto_measured_crossings();
    broken_latitude_at_the_crossing_does_not_lose_an_orbit();
    southbound_crossing_does_not_count_an_orbit();
    orbit_zero_starts_at_one_and_a_snapshot_restores_everything();
}
