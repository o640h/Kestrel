#include <array>
#include <catch2/catch_test_macros.hpp>
#include <kestrel/packets.hpp>

using namespace kestrel::proto;

TEST_CASE("ActuatorCmd matches exact cross-language golden wire bytes", "[packets]") {
    const ActuatorCmd cmd{
        .tick = 0x0102030405060708ULL,
        .battery_heater_on = 1,
        .tank_heater_on = 0,
    };

    // Identical golden byte vector asserted in tests/test_packets.py:
    // header (v=1, id=2, len=10) + tick (u64 big-endian) + bat=1 + tank=0
    const std::array<std::uint8_t, 14> expected = {
        0x01, 0x02, 0x00, 0x0A, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x01, 0x00,
    };

    const auto bytes = cmd.encode();
    REQUIRE(bytes == expected);

    const auto decoded = ActuatorCmd::decode(expected);
    REQUIRE(decoded.has_value());
    REQUIRE(decoded->tick == cmd.tick);
    REQUIRE(decoded->battery_heater_on == 1);
    REQUIRE(decoded->tank_heater_on == 0);
}

TEST_CASE("SensorTick encodes IEEE-754 big-endian doubles and round-trips all fields",
          "[packets]") {
    const SensorTick pkt{
        .tick = 123456,
        .utc_s = 1.5,    // IEEE-754 BE: 3F F8 00 00 00 00 00 00
        .lat_deg = -0.5, // IEEE-754 BE: BF E0 00 00 00 00 00 00
        .lon_deg = -0.1278,
        .alt_m = 525300.0,
        .array_power_w = 0.0,
        .battery_soc = 0.74,
        .load_power_w = 112.5,
        .bus_temp_c = 18.2,
        .battery_temp_c = 4.1,
        .panel_temp_c = -32.5,
        .tank_temp_c = 11.6,
    };

    const auto bytes = pkt.encode();
    REQUIRE(bytes.size() == SensorTick::kEncodedSize);

    // Check utc_s = 1.5 (bytes 12..19) and lat_deg = -0.5 (bytes 20..27) in big-endian
    REQUIRE(bytes[12] == 0x3F);
    REQUIRE(bytes[13] == 0xF8);
    REQUIRE(bytes[19] == 0x00);
    REQUIRE(bytes[20] == 0xBF);
    REQUIRE(bytes[21] == 0xE0);

    const auto decoded = SensorTick::decode(bytes);
    REQUIRE(decoded.has_value());
    REQUIRE(decoded->tick == pkt.tick);
    REQUIRE(decoded->utc_s == pkt.utc_s);
    REQUIRE(decoded->lat_deg == pkt.lat_deg);
    REQUIRE(decoded->lon_deg == pkt.lon_deg);
    REQUIRE(decoded->alt_m == pkt.alt_m);
    REQUIRE(decoded->array_power_w == pkt.array_power_w);
    REQUIRE(decoded->battery_soc == pkt.battery_soc);
    REQUIRE(decoded->load_power_w == pkt.load_power_w);
    REQUIRE(decoded->bus_temp_c == pkt.bus_temp_c);
    REQUIRE(decoded->battery_temp_c == pkt.battery_temp_c);
    REQUIRE(decoded->panel_temp_c == pkt.panel_temp_c);
    REQUIRE(decoded->tank_temp_c == pkt.tank_temp_c);
}

TEST_CASE("decode rejects truncated, wrong-version, and wrong-id packets", "[packets]") {
    const ActuatorCmd cmd{.tick = 7, .battery_heater_on = 1, .tank_heater_on = 1};
    auto bytes = cmd.encode();

    // Truncated
    REQUIRE_FALSE(ActuatorCmd::decode(std::span{bytes}.first(5)).has_value());

    // Wrong version
    auto bad_ver = bytes;
    bad_ver[0] = 99;
    REQUIRE_FALSE(ActuatorCmd::decode(bad_ver).has_value());

    // Wrong packet ID (try decoding ActuatorCmd bytes as SensorTick)
    REQUIRE_FALSE(SensorTick::decode(bytes).has_value());
}
