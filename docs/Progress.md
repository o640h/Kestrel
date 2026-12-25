# Progress

Active phase only. Steps are a guide, not a rigid sequence — revisit or reorder as needed.
Legend: `[x]` done · `[~]` iterating · `[ ]` up next

## Completed

- [x] **Phase 1: First Light** — two-body RK4, GMST + WGS84 geodetic, hand-coded Sun + eclipse (verified against `skyfield`), LIVE/SCENARIO clock, and Textual dashboard with Natural Earth braille ground track.

## Phase 2: The Bus

- [x] J2 in `world`, moved forward from Phase 4 so that the power and thermal models see realistic eclipses:
  - [x] J2 acceleration term alongside `two_body_accel`, with the precession rate checked against the analytic formula
  - [x] Starting orbital plane set from a 10:30 local-time equator crossing in the mission file
  - [x] LIVE start includes the J2 drift since launch, so a restart still matches a continuous run
- [x] Rust toolchain & Cargo crate (`fsw/Cargo.toml`, `rustfmt`, `clippy`, `just` + CI job)
- [x] Single-file packet schema & code generator (Rust + Python field-by-field serialisation)
- [x] Lockstep UDP loop: `world` (Python) ↔ `fsw` (Rust) (`ground` splits out into its own process at the start of Phase 3)
- [x] Power model in `world`: solar arrays (Sun angle), battery SoC, bus & heater loads
- [x] Thermal model in `world`: single node first, then bus, battery, panels, propellant tank
- [~] `fsw` (Rust): heater control, housekeeping telemetry with green/yellow/red limits, event log
- [ ] Headless warm-up (~5 orbits before display) & updated `ground` telemetry + log display

## Next up

- Implement closed-loop hysteresis heater control, green/yellow/red limit monitors, and onboard event log in Rust `fsw/`.
- Add headless warm-up (~5 orbits before display) and show heater states + event log in `ground/app.py`.

## Notes for later

- **Power:** handle 0% battery brownout before the 200 W thruster arrives (Phase 5); add ~95% charging efficiency, panel hot-cell temperature derating (~150 W vs 162 W un-derated), and array ageing when loading `missions/spacecraft.toml`.
- **Warm-up:** start close to settled temperatures (or run ~12+ orbits) so the battery is genuinely mid-cycle on first display.
- **Datasheets (Phases 5–6):** double-check the Simera camera model and 200 W krypton Hall thruster datasheet before locking Phase 5–6 constants.
- **Phase 3 ground & web console:** split `ground` out of `world` (stop the map reading `sim.state`, add ECI position/velocity to `SensorTick` & `Housekeeping`), transition from the Textual TUI to a TypeScript/React web console (3D globe, live/stale telemetry, sparklines with dump gaps, pass table, event log, command console), and add X-band transmitter power load during passes.
