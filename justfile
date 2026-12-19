# run the test suite
test:
    uv run pytest

# lint & format check
check:
    uv run ruff check .
    uv run ruff format --check .

# auto-format code
format:
    uv run ruff format .
