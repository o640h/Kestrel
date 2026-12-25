# Kestrel

A simulated smallsat in a 525 km sun-synchronous orbit that maps coastal blue-carbon habitats. It
runs itself between ground contacts and moves its own orbit to catch the passes it's asked for.

![Concept design for the Phase 3 web console](docs/assets/kestrel-dashboard.png)

*Concept design for the Phase 3 web console, not a screenshot. Today's console runs in the terminal.*

- **World:** orbital mechanics (two-body + J2), Sun/eclipse, power, and 4-node thermal in Python
- **Flight Software:** Rust autonomy and housekeeping running in lockstep over UDP
- **Ground:** Textual terminal console with live `fsw` telemetry and a Natural Earth braille ground track (web console planned for Phase 3)

Phase 1 (First Light) complete; Phase 2 (The Bus) in progress.

```text
world/     orbital mechanics, frames, Sun/eclipse, power, thermal, simulation clock, UDP link
fsw/       Rust flight software crate (edition 2024, no unsafe, zero heap after startup)
protocol/  single-file packet schema and Rust/Python code generator
ground/    Textual terminal console and Natural Earth braille map
missions/  mission configuration files (sso.toml)
tests/     physics, packet, and cross-process UDP verification
docs/      project plan, progress, commands, maths guide and design views
```

`uv sync`, then `just run` (LIVE) or `just run-scenario 100` (time warp).

[Plan](docs/Kestrel.md) · [Changelog](CHANGELOG.md)
