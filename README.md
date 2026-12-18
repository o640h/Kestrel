# Kestrel

A simulated smallsat in a 525 km sun-synchronous orbit that maps coastal blue-carbon habitats. It
runs itself between ground contacts and moves its own orbit to catch the passes it's asked for.

![Kestrel](docs/assets/kestrel-iso.png)

- **World:** hand-coded orbital mechanics, power, thermal, atmosphere, propulsion and attitude in Python
- **Flight software:** C++23 autonomy, estimation, control and housekeeping over UDP
- **Ground:** a quiet Textual terminal console with live or stale telemetry, pass bars and braille ground tracks

Early in development (Phase 1: First Light).

```text
docs/     project plan and design views
```

[Plan](docs/Kestrel.md) · [Changelog](CHANGELOG.md)
