# run the test suite
test:
    uv run pytest

# launch Kestrel in LIVE mode (real UTC)
run:
    uv run python -m ground.app --mode live

# launch Kestrel in SCENARIO mode (time warp)
run-scenario warp="100":
    uv run python -m ground.app --mode scenario --warp {{warp}}

# lint & format check
check:
    uv run ruff check .
    uv run ruff format --check .

# auto-format code
format:
    uv run ruff format .
