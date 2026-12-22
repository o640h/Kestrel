# Commands

## Before pushing (matches CI)

```bash
uv sync --locked   # verify uv.lock matches pyproject.toml
just check         # lint and format check (ruff + clang-format)
just test          # run Python (pytest) and C++ (Catch2 + ASan/UBSan) tests
```

## Individual suites & builds

```bash
just test-py       # Python tests only
just test-cpp      # C++ tests only (Debug + ASan/UBSan)
just build-fsw     # build fsw (default: debug; or: just build-fsw release)
```

## Formatting & dependencies

```bash
just format        # auto-format Python and C++ files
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
