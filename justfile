# Run all tests (C++ + Python, with fsw under ASan + UBSan)
test: (test-cpp "debug") (test-cpp "sanitize")
    KESTREL_FSW_BIN=fsw/build/sanitize/kestrel-fsw uv run pytest

# Run Python unit tests only (no fsw binary needed)
test-py:
    uv run pytest -m "not integration"

# Run cross-process Python <-> C++ integration tests, with fsw under ASan + UBSan
test-integration: (build-fsw "sanitize")
    KESTREL_FSW_BIN=fsw/build/sanitize/kestrel-fsw uv run pytest -m integration

# Build C++ flight software (`debug`, `release` or `sanitize` for ASan + UBSan)
build-fsw preset="debug":
    cd fsw && cmake --preset {{preset}} && cmake --build --preset {{preset}}

# Run C++ flight software tests
test-cpp preset="debug": (build-fsw preset)
    cd fsw && ctest --preset {{preset}}

# Regenerate Python & C++ packet codecs from protocol/packets.toml
gen-protocol:
    uv run python protocol/generate.py

# Install web console packages exactly as locked (skipped when already up to date)
[private]
web-deps:
    cd ground/web && (cmp -s package-lock.json node_modules/.kestrel-lock || (npm ci --no-fund --no-audit && cp package-lock.json node_modules/.kestrel-lock))

# Build the web console into ground/web/dist
build-web: web-deps
    cd ground/web && npm run --silent build

# Launch the web console with world + fsw in LIVE mode (http://localhost:8765)
run *flags: build-fsw build-web
    uv run python -m ground.server --mode live {{flags}}

# Launch the web console in SCENARIO mode (time warp: 1, 10, 100 or 1000)
run-scenario warp="100" *flags: build-fsw build-web
    uv run python -m ground.server --mode scenario --warp {{warp}} {{flags}}

# Serve the frontend with hot reload on :5173, against a `just run` in another terminal
dev-web: web-deps
    cd ground/web && npm run dev

# Lint & format check (Python + C++ + Web)
check: check-py check-cpp check-web

# Type-check & build the web console
check-web: web-deps
    cd ground/web && npm run --silent check
    cd ground/web && npm run --silent build

# Lint, format & type check (Python)
check-py:
    uv run python protocol/generate.py --check
    uv run ruff check .
    uv run ruff format --check .
    uv run pyright

# Lint & format check (C++)
check-cpp: build-fsw
    cd fsw && clang-format --dry-run --Werror src/*.[ch]pp tests/*.[ch]pp
    cd fsw && ls src/*.cpp tests/*.cpp | xargs -P 0 -n 1 clang-tidy --quiet -p build/debug

# Auto-format all Python and C++ files
format:
    uv run ruff format .
    cd fsw && clang-format -i src/*.[ch]pp tests/*.[ch]pp
