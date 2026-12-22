# Run all tests (Python + C++)
test: test-py test-cpp

# Run Python tests
test-py:
    uv run pytest

# Build and run C++ flight software tests (Debug + ASan/UBSan)
test-cpp: build-fsw
    ctest --preset debug

# Configure (if needed) and build C++ flight software
build-fsw preset="debug":
    if [ ! -f build/{{preset}}/build.ninja ]; then cmake --preset {{preset}}; fi
    cmake --build --preset {{preset}}

# Regenerate Python & C++ packet codecs from protocol/packets.toml
gen-protocol:
    uv run python protocol/generate.py

# Launch Kestrel in LIVE mode (real UTC)
run:
    uv run python -m ground.app --mode live

# Launch Kestrel in SCENARIO mode (time warp)
run-scenario warp="100":
    uv run python -m ground.app --mode scenario --warp {{warp}}

# Lint & format check (Python + C++)
check: check-py check-cpp

# Lint & format check (Python)
check-py:
    uv run python protocol/generate.py --check
    uv run ruff check .
    uv run ruff format --check .

# Format check (C++)
check-cpp:
    find fsw -type f \( -name '*.cpp' -o -name '*.hpp' \) -exec clang-format --dry-run --Werror {} +

# Auto-format all Python and C++ files
format:
    uv run ruff format .
    find fsw -type f \( -name '*.cpp' -o -name '*.hpp' \) -exec clang-format -i {} +
