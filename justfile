# Run all tests (Rust + C++ + Python + cross-process integration)
test: build-fsw test-rs (test-cpp "debug") (test-cpp "sanitize")
    uv run pytest

# Run Python unit tests only (no Rust binary needed)
test-py:
    uv run pytest -m "not integration"

# Run cross-process Python <-> Rust integration tests
test-integration: build-fsw (build-cpp "sanitize")
    uv run pytest -m integration

# Run Rust flight software tests
test-rs:
    cargo test --manifest-path fsw/Cargo.toml

# Build Rust flight software (debug by default; pass `--release` for release)
build-fsw *flags:
    cargo build --manifest-path fsw/Cargo.toml {{flags}}

# Build C++ flight software (`debug`, `release` or `sanitize` for ASan + UBSan)
build-cpp preset="debug":
    cd fsw_cpp && cmake --preset {{preset}} && cmake --build --preset {{preset}}

# Run C++ flight software tests
test-cpp preset="debug": (build-cpp preset)
    cd fsw_cpp && ctest --preset {{preset}}

# Regenerate Python, Rust & C++ packet codecs from protocol/packets.toml
gen-protocol:
    uv run python protocol/generate.py

# Install web console packages exactly as locked (skipped when already up to date)
[private]
web-deps:
    cd ground/web && (cmp -s package-lock.json node_modules/.kestrel-lock || (npm ci --no-fund --no-audit && cp package-lock.json node_modules/.kestrel-lock))

# Build the web console into ground/web/dist
build-web: web-deps
    cd ground/web && npm run --silent build

# Launch the web console with world + Rust fsw in LIVE mode (http://localhost:8765)
run *flags: build-fsw build-web
    uv run python -m ground.server --mode live {{flags}}

# Launch the web console in SCENARIO mode (time warp: 1, 10, 100 or 1000)
run-scenario warp="100" *flags: build-fsw build-web
    uv run python -m ground.server --mode scenario --warp {{warp}} {{flags}}

# Serve the frontend with hot reload on :5173, against a `just run` in another terminal
dev-web: web-deps
    cd ground/web && npm run dev

# Lint & format check (Python + Rust + C++ + Web)
check: check-py check-rs check-cpp check-web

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

# Lint & format check (Rust)
check-rs:
    cargo fmt --manifest-path fsw/Cargo.toml --check
    cargo clippy --manifest-path fsw/Cargo.toml --all-targets

# Lint & format check (C++)
check-cpp: build-cpp
    cd fsw_cpp && clang-format --dry-run --Werror src/*.[ch]pp tests/*.[ch]pp
    cd fsw_cpp && ls src/*.cpp tests/*.cpp | xargs -P 0 -n 1 clang-tidy --quiet -p build/debug

# Auto-format all Python, Rust and C++ files
format:
    uv run ruff format .
    cargo fmt --manifest-path fsw/Cargo.toml
    cd fsw_cpp && clang-format -i src/*.[ch]pp tests/*.[ch]pp
