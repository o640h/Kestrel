# Commands

## Before pushing (matches CI)

```bash
uv sync --locked   # verify uv.lock matches pyproject.toml
just check         # protocol check + ruff + pyright + clang-format + clang-tidy + web type-check and build
just test          # run C++ (CTest) and Python (pytest) suites, with fsw under ASan + UBSan
```

## Individual suites & builds

```bash
just test-py       # Python tests only
just test-cpp      # C++ tests only (debug; or: just test-cpp sanitize | release)
just check-cpp     # clang-format and clang-tidy only
just build-fsw     # build fsw (debug; or: just build-fsw sanitize | release)
just check-web     # type-check and build the web console only
just build-web     # build the web console into ground/web/dist
just gen-protocol  # regenerate Python & C++ codecs from protocol/packets.toml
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
just run                 # web console + world + fsw in LIVE mode (real UTC)
just run-scenario        # the same in SCENARIO mode at 100x warp
just run-scenario 1000   # the same at 1000x warp
```

Then open <http://localhost:8765>. Click **Live** or **Scenario** in the top left to change mode or warp.

Extra flags go to `ground/server.py`:

```bash
just run --no-radio-gate             # ignore station contact and stream continuously
just run --no-save                   # neither load nor save the LIVE state in .kestrel/
just run-scenario 100 --port 8800    # serve the console on another port
just run --world-port 9002           # attach to a world.run already on UDP port 9002
```

World starts the debug build of `fsw`. To use another one, set `KESTREL_FSW_BIN`:

```bash
just build-fsw release
KESTREL_FSW_BIN=fsw/build/release/kestrel-fsw just run-scenario 1000
```

To run the world by itself:

```bash
uv run python -m world.run --mode scenario --warp 100 --port 9002 --no-radio-gate
uv run python -m world.run --mode live --state-dir .kestrel    # custom LIVE save directory
uv run python -m world.run --mode live --no-save               # skip loading/saving LIVE state
```

LIVE mode saves its state every 5 minutes and on exit into `.kestrel/` (`live_state.json` and `fsw_state_<tick>.bin`) and catches up automatically on restart. To wipe the saved session and start fresh:

```bash
rm -rf .kestrel
```

## Console commands

Type anywhere on the page. Commands are real-time uplinks and only reach the spacecraft during a pass (typing outside a pass returns `No Contact` without queueing).

| Command | What it does |
| --- | --- |
| `PING` | Checks the command link |
| `TIME_SYNC` | Reports ground time minus onboard time (does not adjust the clock) |
| `DUMP_STORED [utc_s]` | Downloads the recorder and event log, from a Unix time if given |
| `SET_HEATER <battery\|tank> <auto\|on\|off> [seconds]` | Overrides a heater (`on`/`off`) for a duration (default 1800 s, max 86400 s), or returns it to `auto`. Reverts to `auto` automatically when the timer expires or if a red temperature limit trips. |
| `CLEAR_RECORDER` | Empties the onboard telemetry recorder ring buffer (resets fill level to 0%) |
| `HELP`, `CLEAR` | Handled by the page, never sent |

## Working on the frontend

```bash
just run           # terminal 1: server on 8765
just dev-web       # terminal 2: hot-reloading page on http://localhost:5173
```

Colours are variables at the top of `ground/web/src/styles.css`. The centre panel and globe use the `--globe-*` ones.
Saving the file updates the page on 5173 straight away, globe included.
