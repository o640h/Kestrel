# Commands

## Before pushing (matches CI)

```bash
uv sync --locked   # verify uv.lock matches pyproject.toml
just check         # lint and format check (ruff)
just test          # run the test suite (pytest)
```

## Formatting & dependencies

```bash
just format        # auto-format Python files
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
