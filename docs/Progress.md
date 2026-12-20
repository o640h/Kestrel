# Progress

Active phase only. Steps are a guide, not a rigid sequence — revisit or reorder as needed.
Legend: `[x]` done · `[~]` iterating · `[ ]` up next

## Completed

- [x] **Phase 1: First Light** — two-body RK4, GMST + WGS84 geodetic, hand-coded Sun + eclipse (verified against `skyfield`), LIVE/SCENARIO clock, and Textual dashboard with Natural Earth braille ground track.

## Phase 2: The Bus

- [ ] J2 in `world`, moved forward from Phase 4 so that the power and thermal models see realistic eclipses:
  - [ ] J2 acceleration term alongside `two_body_accel`, with the precession rate checked against the analytic formula
  - [ ] Starting orbital plane set from a 10:30 local-time equator crossing in the mission file
  - [ ] LIVE start includes the J2 drift since launch, so a restart still matches a continuous run
- [ ] C++23 toolchain & CMake presets (`debug` with ASan/UBSan + `release`, Catch2, `just` + CI job)
- [ ] Single-file packet schema & code generator (C++ + Python field-by-field serialisation)
- [ ] Lockstep UDP loop: `world` (Python) ↔ `fsw` (C++) ↔ `ground` (Python)
- [ ] Power model in `world`: solar arrays (Sun angle), battery SoC, bus & heater loads
- [ ] Thermal model in `world`: single node first, then bus, battery, panels, propellant tank
- [ ] `fsw` (C++23): heater control, housekeeping telemetry with green/yellow/red limits, event log
- [ ] Headless warm-up (~5 orbits before display) & updated `ground` telemetry + log display

## Next up

- Derive and add the J2 acceleration term in `world/orbit.py`. Without it the orbital plane stays fixed in space, and LIVE has no eclipses around the solstices.
- Then set up the C++23 CMake + Ninja + Clang + Catch2 skeleton in `fsw/` and add the `cpp` CI job.
