# Progress

Active phase only. Steps are a guide, not a rigid sequence — revisit or reorder as needed.
Legend: `[x]` done · `[~]` iterating · `[ ]` up next

## Completed

- [x] **Phase 1: First Light** — two-body RK4, GMST + WGS84 geodetic, hand-coded Sun + eclipse (verified against `skyfield`), LIVE/SCENARIO clock, and Textual dashboard with Natural Earth braille ground track.
- [x] **Phase 2: The Bus** — J2 + 10:30 LTAN SSO, Rust `fsw` (edition 2024, no unsafe, zero heap after startup), single-file packet schema & code generator, lockstep UDP loop, electrical power + 4-node thermal models (aligned with `missions/spacecraft.toml`), closed-loop Rust heater control, green/yellow/red limit monitors, fixed-size event log, and 5-orbit headless LIVE warm-up.

## Phase 3: Talking to It

- [x] CCSDS Space Packet headers on the generated packets, ECI state vector in telemetry, `event_count` resend check, `Command`/`CommandAck` packets, & generated event/limit constants
- [x] Split `ground` out from `world` into its own process (`world/run.py` ↔ `fsw` ↔ `ground/link.py` over CCSDS UDP)
- [x] Ground stations (Svalbard, Punta Arenas), AOS/LOS contact window, pass schedule, and X-band transmitter power load during passes
- [x] Onboard recorder & `EventLog` read-back, `DUMP_STORED` gap-filling (keyed by `tick`/`utc_s`, keeping CCSDS seq gaps for Lost Frames only), commands with acknowledgements, and radio contact gating
- [~] Thin TypeScript/React web console (`ground/web/`): build the full responsive design layout (all panels, 3D globe, sparklines with dump gaps, pass table, event log, command console) from the start; wire live telemetry/commands as each phase lands, and display honest `—` / unmodelled placeholders for later-phase panels (propulsion, attitude) rather than fake data
- [ ] `fsw` state save/restore & LIVE exit snapshots with catch-up on restart

## Next up

- Port the exported mockup into `ground/web/` (Step 3.5: thin TypeScript/React web console + WebSocket bridge), then add `fsw` state save/restore and LIVE exit snapshots with catch-up (Step 3.6).

## Notes for later

- **Power:** handle 0% battery brownout before the 200 W thruster arrives (Phase 5).
- **Datasheets (Phases 5–6):** double-check the Simera camera model and 200 W krypton Hall thruster datasheet before locking Phase 5–6 constants.
