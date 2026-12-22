#include <catch2/catch_test_macros.hpp>

TEST_CASE("fsw toolchain smoke check", "[smoke]") {
    constexpr int kAnswer = 42;
    REQUIRE(kAnswer == 42);
}
