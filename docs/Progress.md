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
- [x] Lockstep UDP loop: `world` (Python) ↔ `fsw` (Rust) ↔ `ground` (Python)
- [x] Power model in `world`: solar arrays (Sun angle), battery SoC, bus & heater loads
- [~] Thermal model in `world`: single node first, then bus, battery, panels, propellant tank
- [ ] `fsw` (Rust): heater control, housekeeping telemetry with green/yellow/red limits, event log
- [ ] Headless warm-up (~5 orbits before display) & updated `ground` telemetry + log display

## Next up

- Socratic check-in & implementation of the thermal model in `world/thermal.py` (single node first, then bus, battery, panels, propellant tank).
- Implement heater control, limit monitors, and event log in Rust `fsw/`.

## Notes for later

- **Power:** handle 0% battery brownout before the 200 W thruster arrives (Phase 5); clarify `net` display when the battery is full and shunting; add ~95% charging efficiency and array ageing, and move `PowerConfig` numbers into data files.
- **Comms (Phase 3):** add X-band transmitter power load during ground passes.
- **Geometry & propulsion (Phases 4–5):** check 120 kg mass against the ~0.14 m³ duct volume when authoring `geometry.toml`, and revisit the 200 W krypton Hall thruster Isp (~1,000 s is safer than 1,500 s).
