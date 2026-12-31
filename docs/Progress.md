# Progress

Active phase only. Steps are a guide, not a rigid sequence — revisit or reorder as needed.
Legend: `[x]` done · `[~]` iterating · `[ ]` up next

## Completed

- [x] **Phase 1: First Light** — two-body RK4, GMST + WGS84 geodetic, hand-coded Sun + eclipse (verified against `skyfield`), LIVE/SCENARIO clock, and Textual dashboard with Natural Earth braille ground track.
- [x] **Phase 2: The Bus** — J2 + 10:30 LTAN SSO, C++20 `fsw` (no exceptions, zero heap after startup), single-file packet schema & code generator, lockstep UDP loop, electrical power + 4-node thermal models (aligned with `missions/spacecraft.toml`), closed-loop C++ heater control, green/yellow/red limit monitors, fixed-size event log, and 5-orbit headless LIVE warm-up.

## Phase 3: Talking to It

- [x] CCSDS Space Packet headers on the generated packets, ECI state vector in telemetry, `event_count` resend check, `Command`/`CommandAck` packets, & generated event/limit constants
- [x] Split `ground` out from `world` into its own process (`world/run.py` ↔ `fsw` ↔ `ground/link.py` over CCSDS UDP)
- [x] Ground stations (Svalbard, Punta Arenas), AOS/LOS contact window, pass schedule, and X-band transmitter power load during passes
- [x] Onboard recorder & `EventLog` read-back, `DUMP_STORED` gap-filling (keyed by `tick`/`utc_s`, keeping CCSDS seq gaps for Lost Frames only), commands with acknowledgements, and radio contact gating
- [x] Thin TypeScript/React web console (`ground/web/`) fed by a WebSocket bridge (`ground/server.py`): Orbit, Systems, Attitude and Commands views, 3D globe, sparklines with dump gaps, pass table, event log and command console; later-phase panels show `—`
- [x] Recorder fill level in `Housekeeping` (`protocol/`, `fsw/`), shown in the Radio panel and the Systems chart
- [x] Limit events carry the limit and its reading, and routine events make way for alarms when the onboard log is full
- [x] Command and restart events from `fsw` (`FSW_STARTED`, `FSW_RESTORED`, `CMD_RECEIVED`, `CMD_REJECTED`), `SET_HEATER` & `CLEAR_RECORDER` commands, and console telecommand docs in `docs/Commands.md`
- [x] `fsw` state save/restore & LIVE snapshots (every 5 minutes and on exit) with catch-up on restart
- [x] `fsw` ported from Rust to C++20 (no exceptions, zero heap after startup, ASan + UBSan in tests), checked byte for byte against the Rust version before it was removed
- [x] `fsw` copes with dead temperature sensors, corrupt tick numbers, late command resends, and broken latitude or clock readings
- [x] S-band and X-band on/off events, a 128-event onboard log, and `ground` recovering from lost telemetry, download packets and mode requests

## Next up

- **Phase 4: Air & Drag** (after committing Phase 3).

## Notes for later

- **Recorder gauge (later):** switch the recorder fill metric from total stored frames to **undownlinked frames** (climbing between passes and dropping after `DUMP_STORED`), needed for the Phase 8 "Recorder full" fault.
- **Power:** handle 0% battery brownout before the 200 W thruster arrives (Phase 5).
- **Console layout (later):** let panels be resized, hidden and shown, within strict limits: fixed column widths to choose from, minimum heights, and one button to reset.
- **Datasheets (Phases 5–6):** double-check the Simera camera model and 200 W krypton Hall thruster datasheet before locking Phase 5–6 constants.
