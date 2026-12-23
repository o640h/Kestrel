# Run all tests (Python + Rust)
test: test-py test-rs

# Run Python tests
test-py:
    uv run pytest

# Run Rust flight software tests
test-rs:
    cargo test --manifest-path fsw/Cargo.toml

# Build Rust flight software (debug by default; pass `--release` for release)
build-fsw *flags:
    cargo build --manifest-path fsw/Cargo.toml {{flags}}

# Regenerate Python & Rust packet codecs from protocol/packets.toml
gen-protocol:
    uv run python protocol/generate.py

# Launch Kestrel in LIVE mode (real UTC)
run:
    uv run python -m ground.app --mode live

# Launch Kestrel in SCENARIO mode (time warp)
run-scenario warp="100":
    uv run python -m ground.app --mode scenario --warp {{warp}}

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
