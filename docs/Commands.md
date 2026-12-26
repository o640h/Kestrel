# Commands

## Before pushing (matches CI)

```bash
uv sync --locked   # verify uv.lock matches pyproject.toml
just check         # protocol check + ruff + rustfmt + clippy
just test          # run Python (pytest) and Rust (cargo test) suites
```

## Individual suites & builds

```bash
just test-py       # Python tests only
just test-rs       # Rust tests only
just build-fsw     # build fsw (debug; or: just build-fsw --release)
just gen-protocol  # regenerate Python & Rust codecs from protocol/packets.toml
```

## Formatting & dependencies

```bash
just format        # auto-format Python and Rust files
uv sync            # install / update .venv from pyproject.toml
uv add <pkg>       # add a runtime dependency
uv add --dev <pkg> # add a dev/test dependency
```

## Running Kestrel

```bash
just run                 # LIVE mode (locked to real UTC)
just run-scenario        # SCENARIO mode at 100x warp (keys 1-4 change warp)
just run-scenario 1000   # SCENARIO mode at 1000x warp
```

Or run `world` (+ Rust `fsw`) and `ground` in separate terminals:

```bash
uv run python -m world.run --mode scenario --warp 100 --port 9002
uv run python -m ground.app --world-port 9002
```

Add `--no-radio-gate` to `world.run` to disable pass contact gating and stream continuously.
