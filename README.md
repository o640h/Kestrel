# Kestrel

A simulated smallsat in a 525 km sun-synchronous orbit that maps coastal blue-carbon habitats. It
runs itself between ground contacts and moves its own orbit to catch the passes it's asked for.

![Kestrel](docs/assets/kestrel-iso.png)

- **World:** orbital mechanics, power, thermal, atmosphere, propulsion and attitude in Python
- **Flight Software:** C++23 autonomy, estimation, control and housekeeping over UDP
- **Ground:** a quiet Textual terminal console with live or stale telemetry, pass bars and braille ground tracks

Phase 1 (First Light) complete; Phase 2 (The Bus) next.

```text
world/     orbital mechanics, frames, Sun/eclipse, simulation clock
ground/    Textual terminal console and Natural Earth braille map
missions/  mission configuration files (sso.toml)
tests/     physics verification against analytic answers and skyfield
docs/      project plan, progress, commands and design views
```

`uv sync`, then `just run` (LIVE) or `just run-scenario 100` (time warp).

[Plan](docs/Kestrel.md) · [Changelog](CHANGELOG.md)
