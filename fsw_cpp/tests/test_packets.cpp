#include "check.hpp"
#include "packets.hpp"

#include <algorithm>
#include <array>
#include <bit>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <optional>
#include <span>

using namespace kestrel;

namespace {

// Packets carry f64 fields as raw IEEE-754 bits, so `double` has to be exactly that
static_assert(std::numeric_limits<double>::is_iec559 && sizeof(double) == 8);

template <std::size_t N>
bool bytes_at(std::span<const std::uint8_t> data, std::size_t off,
              const std::array<std::uint8_t, N>& expected) {
    return std::ranges::equal(data.subspan(off, N), expected);
}

void actuator_cmd_matches_golden_ccsds_wire_bytes() {
    const ActuatorCmd cmd{
        .tick = 0x0102'0304'0506'0708, .battery_heater_on = 1, .tank_heater_on = 0};

    // Identical golden byte vector asserted in tests/test_packets.py:
    // CCSDS primary header (6 bytes):
    //   word0 = 0x0002 (ver=0, type=0 TM, sec=0, apid=2)
    //   word1 = 0xC02A (seq_flags=0b11 standalone, seq=42)
    //   word2 = 0x0009 (payload_size - 1 = 10 - 1 = 9)
    // payload (10 bytes): tick (u64 BE) + bat=1 + tank=0
    const std::array<std::uint8_t, 16> expected{0x00, 0x02, 0xC0, 0x2A, 0x00, 0x09, 0x01, 0x02,
                                                0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x01, 0x00};

    check(cmd.encode_with_seq(42) == expected);
    check(decode_seq(expected) == 42);
    check(ActuatorCmd::decode(expected) == cmd);
}

void sensor_tick_and_commands_round_trip_big_endian_ccsds() {
    const SensorTick pkt{
        .tick = 123'456,
        .utc_s = 1.5, // IEEE-754 BE: 3F F8 00 00 00 00 00 00
        .x_m = -0.5,  // IEEE-754 BE: BF E0 00 00 00 00 00 00
        .y_m = 1'000.0,
        .z_m = 2'000.0,
        .vx_m_s = -100.0,
        .vy_m_s = 7'500.0,
        .vz_m_s = 500.0,
        .lat_deg = -0.5,
        .lon_deg = -0.1278,
        .alt_m = 525'300.0,
        .speed_m_s = 7'600.0,
        .sun_visible = 0,
        .array_power_w = 0.0,
        .battery_soc = 0.74,
        .load_power_w = 112.5,
        .shunted_power_w = 0.0,
        .bus_temp_c = 18.2,
        .battery_temp_c = 4.1,
        .panel_temp_c = -32.5,
        .tank_temp_c = 11.6,
    };

    const auto bytes = pkt.encode();
    check(bytes.size() == SensorTick::ENCODED_SIZE);
    // word0 for TC APID=1: (1 << 12) | 1 = 0x1001
    check(bytes_at<2>(bytes, 0, {0x10, 0x01}));
    // 6-byte header + 8-byte tick = offset 14 for utc_s, offset 22 for x_m
    check(bytes_at<2>(bytes, 14, {0x3F, 0xF8}));
    check(bytes_at<2>(bytes, 22, {0xBF, 0xE0}));
    check(SensorTick::decode(bytes) == pkt);

    const Command tc{.seq_id = 7, .cmd_id = CMD_DUMP_STORED, .arg_u64 = 1'000, .arg_f64 = 0.0};
    const auto tc_bytes = tc.encode_with_seq(7);
    check(bytes_at<2>(tc_bytes, 0, {0x10, 0x05})); // TC APID=5
    check(Command::decode(tc_bytes) == tc);

    const CommandAck ack{.seq_id = 7, .cmd_id = CMD_DUMP_STORED, .status = ACK_OK, .value = 128.0};
    check(CommandAck::decode(ack.encode()) == ack);
}

void decode_rejects_truncated_wrong_version_and_wrong_apid() {
    const ActuatorCmd cmd{.tick = 7, .battery_heater_on = 1, .tank_heater_on = 1};
    const auto bytes = cmd.encode();
    const std::span<const std::uint8_t> view = bytes;

    check(!ActuatorCmd::decode(view.first(5)));
    check(!ActuatorCmd::decode({}));

    auto bad_ver = bytes;
    bad_ver[0] |= 0x20U; // set CCSDS version bits to 1 (invalid)
    check(!ActuatorCmd::decode(bad_ver));

    // 0xFFFF length field must be refused without overflowing
    auto bad_len = bytes;
    bad_len[4] = 0xFF;
    bad_len[5] = 0xFF;
    check(!ActuatorCmd::decode(bad_len));

    check(!SensorTick::decode(bytes));
    check(!decode_seq(view.first(3)));
}

void nan_payload_and_negative_zero_survive_bit_for_bit() {
    for (const std::uint64_t bits : {0x7FF8'0000'0000'1234U, 0x8000'0000'0000'0000U}) {
        const CommandAck ack{.value = std::bit_cast<double>(bits)};
        const std::optional<CommandAck> back = CommandAck::decode(ack.encode());
        check(back.has_value() && std::bit_cast<std::uint64_t>(back->value) == bits);
    }
}

} // namespace

int main() {
    actuator_cmd_matches_golden_ccsds_wire_bytes();
    sensor_tick_and_commands_round_trip_big_endian_ccsds();
    decode_rejects_truncated_wrong_version_and_wrong_apid();
    nan_payload_and_negative_zero_survive_bit_for_bit();
}
