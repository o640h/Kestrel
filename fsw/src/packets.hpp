// AUTO-GENERATED from protocol/packets.toml — do not edit by hand.
#pragma once

#include <array>
#include <bit>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>

namespace kestrel {

inline constexpr std::uint16_t CCSDS_VERSION = 0;
inline constexpr std::size_t HEADER_SIZE = 6;
inline constexpr std::uint16_t SEQ_FLAGS_STANDALONE = 3;

inline constexpr std::uint8_t SEV_INFO = 0;
inline constexpr std::uint8_t SEV_YELLOW = 1;
inline constexpr std::uint8_t SEV_RED = 2;
inline constexpr std::uint16_t EVENT_ECLIPSE_ENTER = 1;
inline constexpr std::uint16_t EVENT_ECLIPSE_EXIT = 2;
inline constexpr std::uint16_t EVENT_BAT_HEATER_ON = 3;
inline constexpr std::uint16_t EVENT_BAT_HEATER_OFF = 4;
inline constexpr std::uint16_t EVENT_TANK_HEATER_ON = 5;
inline constexpr std::uint16_t EVENT_TANK_HEATER_OFF = 6;
inline constexpr std::uint16_t EVENT_LIMIT_YELLOW = 10;
inline constexpr std::uint16_t EVENT_LIMIT_RED = 11;
inline constexpr std::uint16_t EVENT_LIMIT_CLEARED = 12;
inline constexpr std::uint16_t EVENT_FSW_STARTED = 20;
inline constexpr std::uint16_t EVENT_FSW_RESTORED = 21;
inline constexpr std::uint16_t EVENT_CMD_RECEIVED = 22;
inline constexpr std::uint16_t EVENT_CMD_REJECTED = 23;
inline constexpr std::uint16_t EVENT_S_BAND_ON = 30;
inline constexpr std::uint16_t EVENT_S_BAND_OFF = 31;
inline constexpr std::uint16_t EVENT_X_BAND_ON = 32;
inline constexpr std::uint16_t EVENT_X_BAND_OFF = 33;
inline constexpr std::uint32_t LIMIT_BAT_SOC_YELLOW = 1;
inline constexpr std::uint32_t LIMIT_BAT_SOC_RED = 2;
inline constexpr std::uint32_t LIMIT_BAT_TEMP_YELLOW = 4;
inline constexpr std::uint32_t LIMIT_BAT_TEMP_RED = 8;
inline constexpr std::uint32_t LIMIT_BUS_TEMP_YELLOW = 16;
inline constexpr std::uint32_t LIMIT_BUS_TEMP_RED = 32;
inline constexpr std::uint32_t LIMIT_TANK_TEMP_YELLOW = 64;
inline constexpr std::uint32_t LIMIT_TANK_TEMP_RED = 128;
inline constexpr std::uint16_t CMD_PING = 1;
inline constexpr std::uint16_t CMD_TIME_SYNC = 2;
inline constexpr std::uint16_t CMD_DUMP_STORED = 3;
inline constexpr std::uint16_t CMD_SET_HEATER = 4;
inline constexpr std::uint16_t CMD_CLEAR_RECORDER = 5;
inline constexpr std::uint8_t HEATER_TARGET_BATTERY = 0;
inline constexpr std::uint8_t HEATER_TARGET_TANK = 1;
inline constexpr std::uint8_t HEATER_MODE_AUTO = 0;
inline constexpr std::uint8_t HEATER_MODE_ON = 1;
inline constexpr std::uint8_t HEATER_MODE_OFF = 2;
inline constexpr std::uint8_t ACK_OK = 0;
inline constexpr std::uint8_t ACK_REJECTED = 1;
inline constexpr std::uint8_t ACK_UNKNOWN = 2;
inline constexpr std::uint16_t RECORDER_CAP = 512;

/// Write the low `size` bytes of `value`, most significant first, and move `off` past them.
inline void write_be(std::span<std::uint8_t> buf, std::size_t& off, std::uint64_t value,
                     std::size_t size) noexcept {
    for (std::size_t i = 0; i < size; ++i) {
        buf[off + i] = static_cast<std::uint8_t>(value >> (8 * (size - 1 - i)));
    }
    off += size;
}

/// Read `size` bytes, most significant first, and move `off` past them.
[[nodiscard]] inline std::uint64_t read_be(std::span<const std::uint8_t> buf, std::size_t& off,
                                           std::size_t size) noexcept {
    std::uint64_t value = 0;
    for (std::size_t i = 0; i < size; ++i) {
        value = (value << 8U) | buf[off + i];
    }
    off += size;
    return value;
}

inline void write_f64(std::span<std::uint8_t> buf, std::size_t& off, double value) noexcept {
    write_be(buf, off, std::bit_cast<std::uint64_t>(value), 8);
}

[[nodiscard]] inline double read_f64(std::span<const std::uint8_t> buf, std::size_t& off) noexcept {
    return std::bit_cast<double>(read_be(buf, off, 8));
}

/// First header word: version (3 bits), type (1), secondary header flag (1, always 0), APID (11).
[[nodiscard]] constexpr std::uint16_t header_word0(std::uint16_t packet_type,
                                                   std::uint16_t apid) noexcept {
    return static_cast<std::uint16_t>(((CCSDS_VERSION & 0x7U) << 13U) |
                                      (std::uint32_t{packet_type} << 12U) | (apid & 0x7FFU));
}

inline void write_header(std::span<std::uint8_t> buf, std::size_t& off, std::uint16_t word0,
                         std::uint16_t seq, std::uint16_t payload_size) noexcept {
    write_be(buf, off, word0, 2);
    write_be(buf, off, (std::uint64_t{SEQ_FLAGS_STANDALONE} << 14U) | (seq & 0x3FFFU), 2);
    write_be(buf, off, payload_size - std::uint64_t{1}, 2);
}

/// True if `data` is exactly one packet with this first word and payload size.
[[nodiscard]] inline bool header_matches(std::span<const std::uint8_t> data, std::uint16_t word0,
                                         std::uint16_t payload_size) noexcept {
    if (data.size() != HEADER_SIZE + payload_size) {
        return false;
    }
    std::size_t off = 0;
    const std::uint64_t got_word0 = read_be(data, off, 2);
    const std::uint64_t got_word1 = read_be(data, off, 2);
    const std::uint64_t got_word2 = read_be(data, off, 2);
    return got_word0 == word0 && (got_word1 >> 14U) == SEQ_FLAGS_STANDALONE &&
           got_word2 == payload_size - std::uint64_t{1};
}

/// world -> fsw: hardware sensor readings for one 1-second tick
struct SensorTick {
    static constexpr std::uint16_t APID = 1;
    static constexpr std::uint16_t PACKET_TYPE = 1;
    static constexpr std::uint16_t PAYLOAD_SIZE = 163;
    static constexpr std::size_t ENCODED_SIZE = HEADER_SIZE + PAYLOAD_SIZE;
    using Bytes = std::array<std::uint8_t, ENCODED_SIZE>;

    std::uint64_t tick = 0;
    double utc_s = 0.0;
    double x_m = 0.0;
    double y_m = 0.0;
    double z_m = 0.0;
    double vx_m_s = 0.0;
    double vy_m_s = 0.0;
    double vz_m_s = 0.0;
    double lat_deg = 0.0;
    double lon_deg = 0.0;
    double alt_m = 0.0;
    double speed_m_s = 0.0;
    std::uint8_t sun_visible = 0;
    double array_power_w = 0.0;
    double battery_soc = 0.0;
    double load_power_w = 0.0;
    double shunted_power_w = 0.0;
    double bus_temp_c = 0.0;
    double battery_temp_c = 0.0;
    double panel_temp_c = 0.0;
    double tank_temp_c = 0.0;
    std::uint8_t s_band_on = 0;
    std::uint8_t x_band_on = 0;

    bool operator==(const SensorTick&) const = default;

    [[nodiscard]] Bytes encode() const noexcept {
        return encode_with_seq(0);
    }

    [[nodiscard]] Bytes encode_with_seq(std::uint16_t seq) const noexcept {
        Bytes buf{};
        std::size_t off = 0;
        write_header(buf, off, header_word0(PACKET_TYPE, APID), seq, PAYLOAD_SIZE);
        write_be(buf, off, tick, 8);
        write_f64(buf, off, utc_s);
        write_f64(buf, off, x_m);
        write_f64(buf, off, y_m);
        write_f64(buf, off, z_m);
        write_f64(buf, off, vx_m_s);
        write_f64(buf, off, vy_m_s);
        write_f64(buf, off, vz_m_s);
        write_f64(buf, off, lat_deg);
        write_f64(buf, off, lon_deg);
        write_f64(buf, off, alt_m);
        write_f64(buf, off, speed_m_s);
        write_be(buf, off, sun_visible, 1);
        write_f64(buf, off, array_power_w);
        write_f64(buf, off, battery_soc);
        write_f64(buf, off, load_power_w);
        write_f64(buf, off, shunted_power_w);
        write_f64(buf, off, bus_temp_c);
        write_f64(buf, off, battery_temp_c);
        write_f64(buf, off, panel_temp_c);
        write_f64(buf, off, tank_temp_c);
        write_be(buf, off, s_band_on, 1);
        write_be(buf, off, x_band_on, 1);
        return buf;
    }

    [[nodiscard]] static std::optional<SensorTick>
    decode(std::span<const std::uint8_t> data) noexcept {
        if (!header_matches(data, header_word0(PACKET_TYPE, APID), PAYLOAD_SIZE)) {
            return std::nullopt;
        }
        std::size_t off = HEADER_SIZE;
        SensorTick pkt;
        pkt.tick = read_be(data, off, 8);
        pkt.utc_s = read_f64(data, off);
        pkt.x_m = read_f64(data, off);
        pkt.y_m = read_f64(data, off);
        pkt.z_m = read_f64(data, off);
        pkt.vx_m_s = read_f64(data, off);
        pkt.vy_m_s = read_f64(data, off);
        pkt.vz_m_s = read_f64(data, off);
        pkt.lat_deg = read_f64(data, off);
        pkt.lon_deg = read_f64(data, off);
        pkt.alt_m = read_f64(data, off);
        pkt.speed_m_s = read_f64(data, off);
        pkt.sun_visible = static_cast<std::uint8_t>(read_be(data, off, 1));
        pkt.array_power_w = read_f64(data, off);
        pkt.battery_soc = read_f64(data, off);
        pkt.load_power_w = read_f64(data, off);
        pkt.shunted_power_w = read_f64(data, off);
        pkt.bus_temp_c = read_f64(data, off);
        pkt.battery_temp_c = read_f64(data, off);
        pkt.panel_temp_c = read_f64(data, off);
        pkt.tank_temp_c = read_f64(data, off);
        pkt.s_band_on = static_cast<std::uint8_t>(read_be(data, off, 1));
        pkt.x_band_on = static_cast<std::uint8_t>(read_be(data, off, 1));
        return pkt;
    }
};

/// fsw -> world: actuator commands replying to SensorTick (lockstep)
struct ActuatorCmd {
    static constexpr std::uint16_t APID = 2;
    static constexpr std::uint16_t PACKET_TYPE = 0;
    static constexpr std::uint16_t PAYLOAD_SIZE = 10;
    static constexpr std::size_t ENCODED_SIZE = HEADER_SIZE + PAYLOAD_SIZE;
    using Bytes = std::array<std::uint8_t, ENCODED_SIZE>;

    std::uint64_t tick = 0;
    std::uint8_t battery_heater_on = 0;
    std::uint8_t tank_heater_on = 0;

    bool operator==(const ActuatorCmd&) const = default;

    [[nodiscard]] Bytes encode() const noexcept {
        return encode_with_seq(0);
    }

    [[nodiscard]] Bytes encode_with_seq(std::uint16_t seq) const noexcept {
        Bytes buf{};
        std::size_t off = 0;
        write_header(buf, off, header_word0(PACKET_TYPE, APID), seq, PAYLOAD_SIZE);
        write_be(buf, off, tick, 8);
        write_be(buf, off, battery_heater_on, 1);
        write_be(buf, off, tank_heater_on, 1);
        return buf;
    }

    [[nodiscard]] static std::optional<ActuatorCmd>
    decode(std::span<const std::uint8_t> data) noexcept {
        if (!header_matches(data, header_word0(PACKET_TYPE, APID), PAYLOAD_SIZE)) {
            return std::nullopt;
        }
        std::size_t off = HEADER_SIZE;
        ActuatorCmd pkt;
        pkt.tick = read_be(data, off, 8);
        pkt.battery_heater_on = static_cast<std::uint8_t>(read_be(data, off, 1));
        pkt.tank_heater_on = static_cast<std::uint8_t>(read_be(data, off, 1));
        return pkt;
    }
};

/// fsw -> ground: onboard housekeeping telemetry
struct Housekeeping {
    static constexpr std::uint16_t APID = 3;
    static constexpr std::uint16_t PACKET_TYPE = 0;
    static constexpr std::uint16_t PAYLOAD_SIZE = 192;
    static constexpr std::size_t ENCODED_SIZE = HEADER_SIZE + PAYLOAD_SIZE;
    using Bytes = std::array<std::uint8_t, ENCODED_SIZE>;

    std::uint64_t tick = 0;
    double utc_s = 0.0;
    double met_s = 0.0;
    double x_m = 0.0;
    double y_m = 0.0;
    double z_m = 0.0;
    double vx_m_s = 0.0;
    double vy_m_s = 0.0;
    double vz_m_s = 0.0;
    double lat_deg = 0.0;
    double lon_deg = 0.0;
    double alt_m = 0.0;
    double speed_m_s = 0.0;
    double period_s = 0.0;
    std::uint32_t orbit_num = 0;
    std::uint8_t in_eclipse = 0;
    double array_power_w = 0.0;
    double battery_soc = 0.0;
    double load_power_w = 0.0;
    double shunted_power_w = 0.0;
    double bus_temp_c = 0.0;
    double battery_temp_c = 0.0;
    double panel_temp_c = 0.0;
    double tank_temp_c = 0.0;
    std::uint8_t battery_heater_on = 0;
    std::uint8_t tank_heater_on = 0;
    std::uint8_t battery_heater_mode = 0;
    std::uint8_t tank_heater_mode = 0;
    std::uint32_t limit_flags = 0;
    std::uint8_t event_count = 0;
    std::uint16_t recorder_frames = 0;

    bool operator==(const Housekeeping&) const = default;

    [[nodiscard]] Bytes encode() const noexcept {
        return encode_with_seq(0);
    }

    [[nodiscard]] Bytes encode_with_seq(std::uint16_t seq) const noexcept {
        Bytes buf{};
        std::size_t off = 0;
        write_header(buf, off, header_word0(PACKET_TYPE, APID), seq, PAYLOAD_SIZE);
        write_be(buf, off, tick, 8);
        write_f64(buf, off, utc_s);
        write_f64(buf, off, met_s);
        write_f64(buf, off, x_m);
        write_f64(buf, off, y_m);
        write_f64(buf, off, z_m);
        write_f64(buf, off, vx_m_s);
        write_f64(buf, off, vy_m_s);
        write_f64(buf, off, vz_m_s);
        write_f64(buf, off, lat_deg);
        write_f64(buf, off, lon_deg);
        write_f64(buf, off, alt_m);
        write_f64(buf, off, speed_m_s);
        write_f64(buf, off, period_s);
        write_be(buf, off, orbit_num, 4);
        write_be(buf, off, in_eclipse, 1);
        write_f64(buf, off, array_power_w);
        write_f64(buf, off, battery_soc);
        write_f64(buf, off, load_power_w);
        write_f64(buf, off, shunted_power_w);
        write_f64(buf, off, bus_temp_c);
        write_f64(buf, off, battery_temp_c);
        write_f64(buf, off, panel_temp_c);
        write_f64(buf, off, tank_temp_c);
        write_be(buf, off, battery_heater_on, 1);
        write_be(buf, off, tank_heater_on, 1);
        write_be(buf, off, battery_heater_mode, 1);
        write_be(buf, off, tank_heater_mode, 1);
        write_be(buf, off, limit_flags, 4);
        write_be(buf, off, event_count, 1);
        write_be(buf, off, recorder_frames, 2);
        return buf;
    }

    [[nodiscard]] static std::optional<Housekeeping>
    decode(std::span<const std::uint8_t> data) noexcept {
        if (!header_matches(data, header_word0(PACKET_TYPE, APID), PAYLOAD_SIZE)) {
            return std::nullopt;
        }
        std::size_t off = HEADER_SIZE;
        Housekeeping pkt;
        pkt.tick = read_be(data, off, 8);
        pkt.utc_s = read_f64(data, off);
        pkt.met_s = read_f64(data, off);
        pkt.x_m = read_f64(data, off);
        pkt.y_m = read_f64(data, off);
        pkt.z_m = read_f64(data, off);
        pkt.vx_m_s = read_f64(data, off);
        pkt.vy_m_s = read_f64(data, off);
        pkt.vz_m_s = read_f64(data, off);
        pkt.lat_deg = read_f64(data, off);
        pkt.lon_deg = read_f64(data, off);
        pkt.alt_m = read_f64(data, off);
        pkt.speed_m_s = read_f64(data, off);
        pkt.period_s = read_f64(data, off);
        pkt.orbit_num = static_cast<std::uint32_t>(read_be(data, off, 4));
        pkt.in_eclipse = static_cast<std::uint8_t>(read_be(data, off, 1));
        pkt.array_power_w = read_f64(data, off);
        pkt.battery_soc = read_f64(data, off);
        pkt.load_power_w = read_f64(data, off);
        pkt.shunted_power_w = read_f64(data, off);
        pkt.bus_temp_c = read_f64(data, off);
        pkt.battery_temp_c = read_f64(data, off);
        pkt.panel_temp_c = read_f64(data, off);
        pkt.tank_temp_c = read_f64(data, off);
        pkt.battery_heater_on = static_cast<std::uint8_t>(read_be(data, off, 1));
        pkt.tank_heater_on = static_cast<std::uint8_t>(read_be(data, off, 1));
        pkt.battery_heater_mode = static_cast<std::uint8_t>(read_be(data, off, 1));
        pkt.tank_heater_mode = static_cast<std::uint8_t>(read_be(data, off, 1));
        pkt.limit_flags = static_cast<std::uint32_t>(read_be(data, off, 4));
        pkt.event_count = static_cast<std::uint8_t>(read_be(data, off, 1));
        pkt.recorder_frames = static_cast<std::uint16_t>(read_be(data, off, 2));
        return pkt;
    }
};

/// fsw -> ground: onboard autonomous event (numeric ID + value, zero strings)
struct Event {
    static constexpr std::uint16_t APID = 4;
    static constexpr std::uint16_t PACKET_TYPE = 0;
    static constexpr std::uint16_t PAYLOAD_SIZE = 35;
    static constexpr std::size_t ENCODED_SIZE = HEADER_SIZE + PAYLOAD_SIZE;
    using Bytes = std::array<std::uint8_t, ENCODED_SIZE>;

    std::uint64_t tick = 0;
    double utc_s = 0.0;
    std::uint16_t event_id = 0;
    std::uint8_t severity = 0;
    std::uint32_t limit = 0;
    double value = 0.0;
    std::uint32_t num = 0;

    bool operator==(const Event&) const = default;

    [[nodiscard]] Bytes encode() const noexcept {
        return encode_with_seq(0);
    }

    [[nodiscard]] Bytes encode_with_seq(std::uint16_t seq) const noexcept {
        Bytes buf{};
        std::size_t off = 0;
        write_header(buf, off, header_word0(PACKET_TYPE, APID), seq, PAYLOAD_SIZE);
        write_be(buf, off, tick, 8);
        write_f64(buf, off, utc_s);
        write_be(buf, off, event_id, 2);
        write_be(buf, off, severity, 1);
        write_be(buf, off, limit, 4);
        write_f64(buf, off, value);
        write_be(buf, off, num, 4);
        return buf;
    }

    [[nodiscard]] static std::optional<Event> decode(std::span<const std::uint8_t> data) noexcept {
        if (!header_matches(data, header_word0(PACKET_TYPE, APID), PAYLOAD_SIZE)) {
            return std::nullopt;
        }
        std::size_t off = HEADER_SIZE;
        Event pkt;
        pkt.tick = read_be(data, off, 8);
        pkt.utc_s = read_f64(data, off);
        pkt.event_id = static_cast<std::uint16_t>(read_be(data, off, 2));
        pkt.severity = static_cast<std::uint8_t>(read_be(data, off, 1));
        pkt.limit = static_cast<std::uint32_t>(read_be(data, off, 4));
        pkt.value = read_f64(data, off);
        pkt.num = static_cast<std::uint32_t>(read_be(data, off, 4));
        return pkt;
    }
};

/// ground -> fsw: telecommand uplink
struct Command {
    static constexpr std::uint16_t APID = 5;
    static constexpr std::uint16_t PACKET_TYPE = 1;
    static constexpr std::uint16_t PAYLOAD_SIZE = 22;
    static constexpr std::size_t ENCODED_SIZE = HEADER_SIZE + PAYLOAD_SIZE;
    using Bytes = std::array<std::uint8_t, ENCODED_SIZE>;

    std::uint32_t seq_id = 0;
    std::uint16_t cmd_id = 0;
    std::uint64_t arg_u64 = 0;
    double arg_f64 = 0.0;

    bool operator==(const Command&) const = default;

    [[nodiscard]] Bytes encode() const noexcept {
        return encode_with_seq(0);
    }

    [[nodiscard]] Bytes encode_with_seq(std::uint16_t seq) const noexcept {
        Bytes buf{};
        std::size_t off = 0;
        write_header(buf, off, header_word0(PACKET_TYPE, APID), seq, PAYLOAD_SIZE);
        write_be(buf, off, seq_id, 4);
        write_be(buf, off, cmd_id, 2);
        write_be(buf, off, arg_u64, 8);
        write_f64(buf, off, arg_f64);
        return buf;
    }

    [[nodiscard]] static std::optional<Command>
    decode(std::span<const std::uint8_t> data) noexcept {
        if (!header_matches(data, header_word0(PACKET_TYPE, APID), PAYLOAD_SIZE)) {
            return std::nullopt;
        }
        std::size_t off = HEADER_SIZE;
        Command pkt;
        pkt.seq_id = static_cast<std::uint32_t>(read_be(data, off, 4));
        pkt.cmd_id = static_cast<std::uint16_t>(read_be(data, off, 2));
        pkt.arg_u64 = read_be(data, off, 8);
        pkt.arg_f64 = read_f64(data, off);
        return pkt;
    }
};

/// fsw -> ground: acknowledgement for a received telecommand
struct CommandAck {
    static constexpr std::uint16_t APID = 6;
    static constexpr std::uint16_t PACKET_TYPE = 0;
    static constexpr std::uint16_t PAYLOAD_SIZE = 15;
    static constexpr std::size_t ENCODED_SIZE = HEADER_SIZE + PAYLOAD_SIZE;
    using Bytes = std::array<std::uint8_t, ENCODED_SIZE>;

    std::uint32_t seq_id = 0;
    std::uint16_t cmd_id = 0;
    std::uint8_t status = 0;
    double value = 0.0;

    bool operator==(const CommandAck&) const = default;

    [[nodiscard]] Bytes encode() const noexcept {
        return encode_with_seq(0);
    }

    [[nodiscard]] Bytes encode_with_seq(std::uint16_t seq) const noexcept {
        Bytes buf{};
        std::size_t off = 0;
        write_header(buf, off, header_word0(PACKET_TYPE, APID), seq, PAYLOAD_SIZE);
        write_be(buf, off, seq_id, 4);
        write_be(buf, off, cmd_id, 2);
        write_be(buf, off, status, 1);
        write_f64(buf, off, value);
        return buf;
    }

    [[nodiscard]] static std::optional<CommandAck>
    decode(std::span<const std::uint8_t> data) noexcept {
        if (!header_matches(data, header_word0(PACKET_TYPE, APID), PAYLOAD_SIZE)) {
            return std::nullopt;
        }
        std::size_t off = HEADER_SIZE;
        CommandAck pkt;
        pkt.seq_id = static_cast<std::uint32_t>(read_be(data, off, 4));
        pkt.cmd_id = static_cast<std::uint16_t>(read_be(data, off, 2));
        pkt.status = static_cast<std::uint8_t>(read_be(data, off, 1));
        pkt.value = read_f64(data, off);
        return pkt;
    }
};

} // namespace kestrel
