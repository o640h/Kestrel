# Changelog

## 19/12/26

### Added

- Two-body orbital mechanics and fixed-step RK4 integrator (`world/constants.py`, `world/orbit.py`), verified for circular period and 1,000-orbit energy conservation.
- Earth rotation (GMST) and ECI → ECEF → WGS84 geodetic conversions (`world/frames.py`), verified against `skyfield`.
- Hand-coded Sun direction in ECI and cylindrical Earth shadow model (`world/sun.py`), verified against JPL DE421 via `skyfield`.
- Mission config (`missions/sso.toml`) and fixed-step LIVE/SCENARIO simulation loop (`world/sim.py`).
- Quiet-columns Textual dashboard (`ground/app.py`) with translucent terminal styling, 12 Hz sub-second interpolation, and Natural Earth braille ground track with twilight shading (`ground/map.py`).

## 18/12/26

### Added

- Project plan (`docs/Kestrel.md`), repository setup, `AGENTS.md`, and initial `README.md`.
