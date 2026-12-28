#include "check.hpp"

#include <limits>

// Packets carry f64 fields as raw IEEE-754 bits, so `double` has to be exactly that.
int main() {
    check(std::numeric_limits<double>::is_iec559);
    check(sizeof(double) == 8);
}
