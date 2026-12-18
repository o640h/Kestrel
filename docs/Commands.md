# Commands

## Before pushing (matches CI)

```bash
uv sync --locked   # verify uv.lock matches pyproject.toml
just check         # lint and format check (ruff)
just test          # run the test suite (pytest)
```

## Formatting & dependencies

```bash
just fmt           # auto-format Python files
uv sync            # install / update .venv from pyproject.toml
uv add <pkg>       # add a runtime dependency
uv add --dev <pkg> # add a dev/test dependency
```

## Running Kestrel

*(Added as each component lands — `just run` once Phase 1's dashboard is ready.)*
