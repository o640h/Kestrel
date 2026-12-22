// AUTO-GENERATED from protocol/packets.toml — do not edit by hand.
#pragma once

#include <array>
#include <bit>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>

namespace kestrel::proto {

inline constexpr std::uint8_t kProtocolVersion = 1;
inline constexpr std::size_t kHeaderSize = 4;

namespace detail {

inline void write_u8(std::span<std::uint8_t> buf, std::size_t &off, std::uint8_t v) {
    buf[off++] = v;
}

inline void write_u16(std::span<std::uint8_t> buf, std::size_t &off, std::uint16_t v) {
    buf[off++] = static_cast<std::uint8_t>(v >> 8);
    buf[off++] = static_cast<std::uint8_t>(v & 0xFFU);
}

inline void write_u32(std::span<std::uint8_t> buf, std::size_t &off, std::uint32_t v) {
    for (int shift = 24; shift >= 0; shift -= 8) {
        buf[off++] = static_cast<std::uint8_t>((v >> shift) & 0xFFU);
    }
}

inline void write_u64(std::span<std::uint8_t> buf, std::size_t &off, std::uint64_t v) {
    for (int shift = 56; shift >= 0; shift -= 8) {
        buf[off++] = static_cast<std::uint8_t>((v >> shift) & 0xFFU);
    }
}

inline void write_f64(std::span<std::uint8_t> buf, std::size_t &off, double v) {
    write_u64(buf, off, std::bit_cast<std::uint64_t>(v));
}

inline std::uint8_t read_u8(std::span<const std::uint8_t> buf, std::size_t &off) {
    return buf[off++];
}

inline std::uint16_t read_u16(std::span<const std::uint8_t> buf, std::size_t &off) {
    const auto hi = static_cast<std::uint16_t>(buf[off++]);
    const auto lo = static_cast<std::uint16_t>(buf[off++]);
    return static_cast<std::uint16_t>((hi << 8) | lo);
}

inline std::uint32_t read_u32(std::span<const std::uint8_t> buf, std::size_t &off) {
    std::uint32_t v = 0;
    for (int i = 0; i < 4; ++i) {
        v = (v << 8) | static_cast<std::uint32_t>(buf[off++]);
    }
    return v;
}

inline std::uint64_t read_u64(std::span<const std::uint8_t> buf, std::size_t &off) {
    std::uint64_t v = 0;
    for (int i = 0; i < 8; ++i) {
        v = (v << 8) | static_cast<std::uint64_t>(buf[off++]);
    }
    return v;
}

inline double read_f64(std::span<const std::uint8_t> buf, std::size_t &off) {
    return std::bit_cast<double>(read_u64(buf, off));
}

} // namespace detail

// world -> fsw: hardware sensor readings for one 1-second tick
struct SensorTick {
    static constexpr std::uint8_t kId = 1;
    static constexpr std::uint16_t kPayloadSize = 96;
    static constexpr std::size_t kEncodedSize = kHeaderSize + kPayloadSize;

    std::uint64_t tick{};
    double utc_s{};
    double lat_deg{};
    double lon_deg{};
    double alt_m{};
    double array_power_w{};
    double battery_soc{};
    double load_power_w{};
    double bus_temp_c{};
    double battery_temp_c{};
    double panel_temp_c{};
    double tank_temp_c{};

    [[nodiscard]] std::array<std::uint8_t, kEncodedSize> encode() const {
        std::array<std::uint8_t, kEncodedSize> buf{};
        std::size_t off = 0;
        detail::write_u8(buf, off, kProtocolVersion);
        detail::write_u8(buf, off, kId);
        detail::write_u16(buf, off, kPayloadSize);
        detail::write_u64(buf, off, tick);
        detail::write_f64(buf, off, utc_s);
        detail::write_f64(buf, off, lat_deg);
        detail::write_f64(buf, off, lon_deg);
        detail::write_f64(buf, off, alt_m);
        detail::write_f64(buf, off, array_power_w);
        detail::write_f64(buf, off, battery_soc);
        detail::write_f64(buf, off, load_power_w);
        detail::write_f64(buf, off, bus_temp_c);
        detail::write_f64(buf, off, battery_temp_c);
        detail::write_f64(buf, off, panel_temp_c);
        detail::write_f64(buf, off, tank_temp_c);
        return buf;
    }

    [[nodiscard]] static std::optional<SensorTick> decode(std::span<const std::uint8_t> data) {
        if (data.size() != kEncodedSize) {
            return std::nullopt;
        }
        std::size_t off = 0;
        const auto ver = detail::read_u8(data, off);
        const auto id = detail::read_u8(data, off);
        const auto len = detail::read_u16(data, off);
        if (ver != kProtocolVersion || id != kId || len != kPayloadSize) {
            return std::nullopt;
        }
        SensorTick pkt{};
        pkt.tick = detail::read_u64(data, off);
        pkt.utc_s = detail::read_f64(data, off);
        pkt.lat_deg = detail::read_f64(data, off);
        pkt.lon_deg = detail::read_f64(data, off);
        pkt.alt_m = detail::read_f64(data, off);
        pkt.array_power_w = detail::read_f64(data, off);
        pkt.battery_soc = detail::read_f64(data, off);
        pkt.load_power_w = detail::read_f64(data, off);
        pkt.bus_temp_c = detail::read_f64(data, off);
        pkt.battery_temp_c = detail::read_f64(data, off);
        pkt.panel_temp_c = detail::read_f64(data, off);
        pkt.tank_temp_c = detail::read_f64(data, off);
        return pkt;
    }
};

// fsw -> world: actuator commands replying to SensorTick (lockstep)
struct ActuatorCmd {
    static constexpr std::uint8_t kId = 2;
    static constexpr std::uint16_t kPayloadSize = 10;
    static constexpr std::size_t kEncodedSize = kHeaderSize + kPayloadSize;

    std::uint64_t tick{};
    std::uint8_t battery_heater_on{};
    std::uint8_t tank_heater_on{};

    [[nodiscard]] std::array<std::uint8_t, kEncodedSize> encode() const {
        std::array<std::uint8_t, kEncodedSize> buf{};
        std::size_t off = 0;
        detail::write_u8(buf, off, kProtocolVersion);
        detail::write_u8(buf, off, kId);
        detail::write_u16(buf, off, kPayloadSize);
        detail::write_u64(buf, off, tick);
        detail::write_u8(buf, off, battery_heater_on);
        detail::write_u8(buf, off, tank_heater_on);
        return buf;
    }

    [[nodiscard]] static std::optional<ActuatorCmd> decode(std::span<const std::uint8_t> data) {
        if (data.size() != kEncodedSize) {
            return std::nullopt;
        }
        std::size_t off = 0;
        const auto ver = detail::read_u8(data, off);
        const auto id = detail::read_u8(data, off);
        const auto len = detail::read_u16(data, off);
        if (ver != kProtocolVersion || id != kId || len != kPayloadSize) {
            return std::nullopt;
        }
        ActuatorCmd pkt{};
        pkt.tick = detail::read_u64(data, off);
        pkt.battery_heater_on = detail::read_u8(data, off);
        pkt.tank_heater_on = detail::read_u8(data, off);
        return pkt;
    }
};

// fsw -> ground (via world): onboard housekeeping telemetry
struct Housekeeping {
    static constexpr std::uint8_t kId = 3;
    static constexpr std::uint16_t kPayloadSize = 119;
    static constexpr std::size_t kEncodedSize = kHeaderSize + kPayloadSize;

    std::uint64_t tick{};
    double utc_s{};
    double met_s{};
    double lat_deg{};
    double lon_deg{};
    double alt_m{};
    double period_s{};
    std::uint8_t in_eclipse{};
    double array_power_w{};
    double battery_soc{};
    double load_power_w{};
    double bus_temp_c{};
    double battery_temp_c{};
    double panel_temp_c{};
    double tank_temp_c{};
    std::uint8_t battery_heater_on{};
    std::uint8_t tank_heater_on{};
    std::uint32_t limit_flags{};

    [[nodiscard]] std::array<std::uint8_t, kEncodedSize> encode() const {
        std::array<std::uint8_t, kEncodedSize> buf{};
        std::size_t off = 0;
        detail::write_u8(buf, off, kProtocolVersion);
        detail::write_u8(buf, off, kId);
        detail::write_u16(buf, off, kPayloadSize);
        detail::write_u64(buf, off, tick);
        detail::write_f64(buf, off, utc_s);
        detail::write_f64(buf, off, met_s);
        detail::write_f64(buf, off, lat_deg);
        detail::write_f64(buf, off, lon_deg);
        detail::write_f64(buf, off, alt_m);
        detail::write_f64(buf, off, period_s);
        detail::write_u8(buf, off, in_eclipse);
        detail::write_f64(buf, off, array_power_w);
        detail::write_f64(buf, off, battery_soc);
        detail::write_f64(buf, off, load_power_w);
        detail::write_f64(buf, off, bus_temp_c);
        detail::write_f64(buf, off, battery_temp_c);
        detail::write_f64(buf, off, panel_temp_c);
        detail::write_f64(buf, off, tank_temp_c);
        detail::write_u8(buf, off, battery_heater_on);
        detail::write_u8(buf, off, tank_heater_on);
        detail::write_u32(buf, off, limit_flags);
        return buf;
    }

    [[nodiscard]] static std::optional<Housekeeping> decode(std::span<const std::uint8_t> data) {
        if (data.size() != kEncodedSize) {
            return std::nullopt;
        }
        std::size_t off = 0;
        const auto ver = detail::read_u8(data, off);
        const auto id = detail::read_u8(data, off);
        const auto len = detail::read_u16(data, off);
        if (ver != kProtocolVersion || id != kId || len != kPayloadSize) {
            return std::nullopt;
        }
        Housekeeping pkt{};
        pkt.tick = detail::read_u64(data, off);
        pkt.utc_s = detail::read_f64(data, off);
        pkt.met_s = detail::read_f64(data, off);
        pkt.lat_deg = detail::read_f64(data, off);
        pkt.lon_deg = detail::read_f64(data, off);
        pkt.alt_m = detail::read_f64(data, off);
        pkt.period_s = detail::read_f64(data, off);
        pkt.in_eclipse = detail::read_u8(data, off);
        pkt.array_power_w = detail::read_f64(data, off);
        pkt.battery_soc = detail::read_f64(data, off);
        pkt.load_power_w = detail::read_f64(data, off);
        pkt.bus_temp_c = detail::read_f64(data, off);
        pkt.battery_temp_c = detail::read_f64(data, off);
        pkt.panel_temp_c = detail::read_f64(data, off);
        pkt.tank_temp_c = detail::read_f64(data, off);
        pkt.battery_heater_on = detail::read_u8(data, off);
        pkt.tank_heater_on = detail::read_u8(data, off);
        pkt.limit_flags = detail::read_u32(data, off);
        return pkt;
    }
};

} // namespace kestrel::proto
