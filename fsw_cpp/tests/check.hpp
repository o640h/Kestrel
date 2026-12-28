#pragma once

#include <cstdio>
#include <cstdlib>
#include <source_location>

/// Stop the test program at the first failed check and say where it was.
/// Unlike `assert`, this still runs in Release builds.
inline void check(bool passed, std::source_location where = std::source_location::current()) {
    if (!passed) {
        std::fprintf(stderr, "%s:%u: check failed in %s\n", where.file_name(), where.line(),
                     where.function_name());
        std::exit(EXIT_FAILURE);
    }
}
