# Kestrel

A simulated smallsat in a 525 km sun-synchronous orbit that maps coastal blue-carbon habitats. It
runs itself between ground contacts and moves its own orbit to catch the passes it's asked for.

![Kestrel web console during a night pass over Europe, in contact with Svalbard](docs/assets/kestrel-dashboard.png)

- **World:** orbital mechanics (two-body + J2), Sun/eclipse, power, and 4-node thermal in Python
- **Flight Software:** Rust autonomy and housekeeping running in lockstep over UDP
- **Ground:** thin TypeScript/React web console, fed over WebSocket by a Python bridge that speaks CCSDS over UDP

Phase 2 (The Bus) complete; Phase 3 (Talking to It) nearly done.

```text
world/     orbital mechanics, frames, Sun/eclipse, power, thermal, simulation clock, UDP link
fsw/       Rust flight software crate (edition 2024, no unsafe, zero heap after startup)
protocol/  single-file packet schema and Rust/Python code generator
ground/    ground link client, WebSocket bridge (server.py) and web console (web/)
missions/  mission configuration files (sso.toml)
tests/     physics, packet, and cross-process UDP verification
docs/      project plan, progress, commands, maths guide and design views
```

Needs `uv`, Rust, Node and `just`. Run `uv sync`, then `just run` (LIVE) or `just run-scenario 100` (time warp),
and open <http://localhost:8765>.

Globe imagery: terrain from NASA Earth Observatory's [topography map][topo] (Jesse Allen, using GEBCO data from
the British Oceanographic Data Centre), city lights from its [Black Marble 2016][night] map, and coastlines and
lakes from [Natural Earth][ne] (public domain). All three were resampled for the web console.

[topo]: https://science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/topography-bathymetry-maps
[night]: https://science.nasa.gov/earth/earth-observatory/earth-at-night/maps
[ne]: https://www.naturalearthdata.com

[Plan](docs/Kestrel.md) · [Changelog](CHANGELOG.md)
