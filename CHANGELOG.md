# Changelog

## 20/12/26

### Added

- Terrain relief on the ground track map, with dot density following elevation, plus finer 1:50m coastlines and large lakes (`ground/map.py`, `ground/data/`).
- J2 oblateness perturbation (`j2_accel`, `gravity_accel`, `j2_nodal_precession_rate`, `orbit_raan`), 10:30 local-time starting plane (`ltan_hours` in `missions/sso.toml`), and J2 nodal drift in LIVE mode, verified against the analytic rate and a 30-day sun-synchronous run.

### Changed

- Orbit line fades with age behind Kestrel, is dotted ahead, and is tinted in Earth's shadow.
- Map scales to fill the terminal.
- J2 moved from Phase 4 to the start of Phase 2, so that power and thermal see realistic eclipses.

### Fixed

- Key hints sat one row below the visible screen, and a scrollbar could make the map wrap.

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
