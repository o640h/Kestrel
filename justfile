# Run all tests (Rust + Python + cross-process integration)
test: build-fsw test-rs
    uv run pytest

# Run Python unit tests only (no Rust binary needed)
test-py:
    uv run pytest -m "not integration"

# Run cross-process Python <-> Rust integration tests
test-integration: build-fsw
    uv run pytest -m integration

# Run Rust flight software tests
test-rs:
    cargo test --manifest-path fsw/Cargo.toml

# Build Rust flight software (debug by default; pass `--release` for release)
build-fsw *flags:
    cargo build --manifest-path fsw/Cargo.toml {{flags}}

# Regenerate Python & Rust packet codecs from protocol/packets.toml
gen-protocol:
    uv run python protocol/generate.py

# Launch world + Rust fsw in LIVE mode (web console arrives in Step 3.5)
run: build-fsw
    uv run python -m world.run --mode live

# Launch world + Rust fsw in SCENARIO mode (time warp)
run-scenario warp="100": build-fsw
    uv run python -m world.run --mode scenario --warp {{warp}}

# Lint & format check (Python + Rust)
check: check-py check-rs

# Lint & format check (Python)
check-py:
    uv run python protocol/generate.py --check
    uv run ruff check .
    uv run ruff format --check .

# Lint & format check (Rust)
check-rs:
    cargo fmt --manifest-path fsw/Cargo.toml --check
    cargo clippy --manifest-path fsw/Cargo.toml --all-targets

# Auto-format all Python and Rust files
format:
    uv run ruff format .
    cargo fmt --manifest-path fsw/Cargo.toml
