#pragma once

#include "events.hpp"
#include "limits.hpp"
#include "orbit.hpp"
#include "packets.hpp"
#include "recorder.hpp"
#include "thermal.hpp"

#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>

namespace kestrel {

/// Everything fsw emits for one tick (fixed-size, zero heap allocation).
struct StepOutput {
    Housekeeping hk;
    ActuatorCmd cmd;
    TickEvents events;

    bool operator==(const StepOutput&) const = default;
};

/// The acknowledgement for a command, and how many dumped packets go out before it.
struct CommandResult {
    CommandAck ack;
    std::size_t hk_count = 0;
    std::size_t event_count = 0;
};

/// All onboard state that survives a restart. `state.cpp` writes it to disk field by field.
struct FlightState {
    double epoch_s = 0.0;
    std::uint64_t steps_executed = 0;
    OrbitTracker orbit{std::uint32_t{1}};
    std::optional<bool> prev_in_eclipse = std::nullopt;
    HeaterController heaters;
    LimitMonitor limits;
    EventLog event_log;
    TelemetryRecorder recorder;
    std::optional<StepOutput> last_reply = std::nullopt;
    std::optional<CommandAck> last_ack = std::nullopt;
};

/// Core onboard flight software (no networking, zero heap allocation).
class FlightSoftware {
public:
    FlightSoftware(double epoch_s, std::uint32_t start_orbit) noexcept;
    explicit FlightSoftware(const FlightState& saved) noexcept : state_(saved) {}

    /// Arm a one-shot EVENT_FSW_RESTORED to emit on the next step() after restoring from disk.
    void arm_restored_event(double away_s) noexcept;

    /// Handle one SensorTick in lockstep.
    /// - Duplicate tick (== last): returns the saved reply without re-stepping.
    /// - Stale old tick (< last): returns nothing (ignored).
    /// - New tick (> last): steps once, saves the reply, and returns it.
    [[nodiscard]] std::optional<StepOutput> step(const SensorTick& sensor) noexcept;

    /// Execute one uplinked telecommand (zero heap: caller supplies the buffers).
    [[nodiscard]] CommandResult handle_command(const Command& cmd, std::span<Housekeeping> hk_out,
                                               std::span<Event> ev_out) noexcept;

    [[nodiscard]] std::optional<std::uint64_t> last_tick() const noexcept;

    [[nodiscard]] const FlightState& state() const noexcept {
        return state_;
    }

private:
    [[nodiscard]] CommandAck execute(const Command& cmd) noexcept;
    [[nodiscard]] CommandAck set_heater(const Command& cmd) noexcept;

    FlightState state_;
    std::optional<double> pending_restored_away_s_ = std::nullopt;
};

} // namespace kestrel
