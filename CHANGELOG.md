# Changelog

## 30/12/26

### Added

- Events when S-band and X-band switch on and off. `SensorTick` now tells `fsw` which radios are in contact.
- LIVE saves every 5 minutes as well as on exit, so a crash or power cut loses minutes rather than the session.

### Changed

- The onboard event log holds 128 events instead of 64, about a day's worth.
- Save files are now version 4. An older one is not read: LIVE starts with a fresh warm-up instead.
- `STATUS` from `world` carries the next frame and event sequence counts.
- The physics runs about 70% faster with identical results: stations below the horizon are skipped, and the RK4 step works on plain numbers.
- `STATUS` also counts passes, so `ground` notices a new one even if it missed the end of the last.
- Events carry an onboard number (`num`), counted from launch.

### Fixed

- A stored-data download asks again for a page when a packet was lost, even if live packets arrived alongside it.
- Live frames and events lost during a pass are fetched from the onboard recorder and event log straight away.
- Two identical commands in the same second show as two events.
- `fsw` refuses an `--epoch` or `--away-s` that is not a real time, and ignores a corrupt first tick.
- Autosave asks `fsw` once and waits, so a slow disk no longer stops LIVE.
- A live event lost just before a later frame is now fetched as well.
- Predicted pass peaks are right to the second. They were up to 3.6° low near overhead.
- A heater override shows its own mode on its last tick instead of `Auto`.
- Orbits hidden by a dead latitude sensor are counted once it recovers, and a clock stepping back cannot give a false period.
- Closing the console during a LIVE start no longer leaves `fsw` running.
- Setting the computer's clock back restarts LIVE instead of freezing it.
- A malformed web origin is refused with a 403 instead of a server error.
- A mode switch whose request was lost is sent again, instead of leaving the console waiting forever.
- Yellow alarms leave a full event log before red ones, so rejected commands cannot push out a red alarm.
- A repeated or late packet no longer adds thousands to Lost Frames.
- A browser tab that stops reading no longer holds up the others.

## 28/12/26

### Added

- Address and undefined-behaviour sanitizer builds of `fsw`, used by every C++ and cross-process test, and a test that fails if the flight loop ever touches the heap.
- `KESTREL_FSW_BIN`, which picks the `fsw` build that `world` starts.

### Changed

- Flight software ported from Rust to C++20 (`fsw/`, CMake and Ninja), with the same modules, packets, save files and command-line options. Before the Rust version was removed, both ran side by side on three seeded streams of 12,000 ticks, with faults, resends, telecommands and restarts from each other's save files, and every byte they sent or saved matched.
- `protocol/generate.py` writes C++ codecs in place of the Rust ones.
- `just build-fsw` takes `debug`, `release` or `sanitize`; `just test-cpp` and `just check-cpp` replace `test-rs` and `check-rs`.
- Save files are now version 2. An older one is not read: LIVE starts with a fresh warm-up instead.
- `docs/Kestrel.md` describes the web console rather than the terminal one it replaced.

### Fixed

- A heater turns off when its temperature sensor dies, instead of staying as it was.
- One corrupt tick number no longer makes `fsw` ignore every tick after it.
- A late resend of any of the last eight commands is answered without running it again, not just the newest.
- A broken latitude reading at the equator no longer loses an orbit from the count.
- Frames and events recorded while the clock reading is broken carry a time counted on from the last good one, so they can still be downloaded.

## 27/12/26

### Added

- `--no-save` for `just run` and `just run-scenario`, which leaves the saved LIVE state alone.

### Changed

- Less text throughout: statuses are one or two words, events drop readings shown elsewhere, and notes that repeated what the panel already shows are gone.
- One muted tone for every line, mark and link in the console, in place of a mix of blues, green and purple. Text is grey, active things are brighter, and only amber and red stand out.
- Heaters have a fixed place each in Thermal, with a dot that lights while heating and turns square while a command is holding it.
- A crossed limit colours its whole slider and its chart, not just the number.
- Numbers line up in the left rail whatever their unit, and each slider sits closer to its own row.
- Limits shows units, battery charge is called Charge throughout, net power always shows its sign, and History uses the console's words for a command's result.

### Fixed

- A station's name stays on one side of its dot, instead of jumping across during contact.
- Commands accepted in the same second no longer leave repeated, out-of-order rows in Events.
- The chart cursor stays under a still pointer at high warp, instead of sliding off with the data.
- Slider dots no longer vanish for a moment as contact begins.
- The console shows new commands again when the server restarts after a `CLEAR`.
- Battery, Arrays, Load and Recorder chart axes no longer go below zero.
- Switching quickly between Live and Scenario lands on the last mode asked for, without passing through the others or dropping frames.
- `Follow` works above 100×, where the camera otherwise holds still.
- Charts no longer show false gaps at 1000×: the world reports at least every 30 s of mission time.
- `HELP` keeps its place among later commands, and half-typed text survives a tab change or a look through history.
- Everything fits on a 1280 × 720 screen.

## 26/12/26

### Added

- Atomic LIVE save/restore & catch-up (`fsw/src/state.rs`, `world/snapshot.py`): `fsw` writes its own CRC32-checked binary state (`.kestrel/fsw_state.bin`, zero heap after startup) and `world` writes `.kestrel/live_state.json` at the exact same tick on exit or mode switch, with headless 1 s lockstep catch-up (up to 12 hours, with progress output for long gaps), `EVENT_FSW_RESTORED`, and clean fallback to warm-up on corrupt/old/mismatched saves.
- `SET_HEATER <battery|tank> <auto|on|off> [seconds]` and `CLEAR_RECORDER` telecommands in Rust `fsw` and the web console, with timed manual heater overrides (default 30 mins, auto-reverting on expiry or red temperature limits), `battery_heater_mode` / `tank_heater_mode` in `Housekeeping` and the Thermal panel, `(seq_id, cmd_id)` command deduplication, `FSW_STARTED` / `FSW_RESTORED` / `CMD_RECEIVED` / `CMD_REJECTED` events, and console command docs in `docs/Commands.md`.
- Mission Elapsed Time (`MET`) readout in the web console top bar beside `UTC`, ticking in lockstep with the spacecraft clock across all views.
- Recorder fill level (`recorder_frames` and `RECORDER_CAP = 512` in `protocol/packets.toml`), populated by Rust `fsw` in `Housekeeping` and wired into the web console's Radio panel and Systems Recorder chart.
- Real last-pass snapshot on LIVE start outside contact: `world/run.py` now opens `ground` with telemetry, events, and ~1 hour of recorded history from the last real pass during warm-up so `LOS` counts genuinely from that pass instead of from app launch.
- Web console: `ground/server.py` bridges `GroundLink` to the browser over WebSocket (20 Hz poll, 4 Hz JSON snapshots, loopback only), and `ground/web/` (Vite, React, TypeScript) renders it as Orbit, Systems, Attitude and Commands views with a WebGL globe, sparklines that break across missing data, and a command console. All derived values (orbit elements, look angles, passes, predicted position) are computed in Python; propulsion, attitude and planning panels show `—` until their phases.
- Smooth globe motion: the server runs the globe on an evenly paced clock, and the browser blends between its scenes at the display's frame rate, half a second behind.
- Globe rendering and camera: NASA terrain and night lights with Natural Earth coastlines, filtered so it does not shimmer, a fainter graticule and a thinner atmosphere rim; a camera that turns evenly with the orbit, glides after a drag and returns to the craft after 10 seconds idle; and slow ripples from a ground station in contact.
- Header with a live or scenario indicator that opens a mode switch and speed slider, the current station or next pass, and UTC, counted in the same whole seconds so they tick together. Time since loss of signal shows in the Radio panel, and sunlight or eclipse in the Orbit panel.
- Power flow in watts for every load: the server shares the measured total between avionics, X-band transmitter and heaters, and shows shunted power alongside.
- Orbit, state vector and sunlight stay current between passes: the ground coasts the last downlinked state forward, and the next pass corrects it.
- Blue for battery charge, temperatures and the charts, with each slider matching its number; yellow and red take over both when a limit is crossed.
- Events and the console scroll back through everything held, with a hairline scrollbar that fades out at the newest line.
- A quiet outline of the globe while telemetry loads or a new session starts, which fades into the first real scene.
- Motion in the web console: staggered load-in, sliding tab highlight, view transitions, a pulse along live power paths and row hover, all off when the system asks for reduced motion.
- `GroundLink.start_dump()`, `dumping`, `dump_records` and an `acks` queue, so typed `DUMP_STORED` commands page through the whole recorder and no acknowledgement is lost when several arrive together.
- Zero-heap Rust onboard telemetry recorder (`fsw/src/recorder.rs`), chronological `EventLog` read-back, `Command`/`CommandAck` handler (`PING`, `TIME_SYNC`, `DUMP_STORED`), and radio contact gating in `world/run.py` + `ground/link.py` (packets only flow during station passes, automatic `DUMP_STORED` at AOS, stale indicator outside contact).
- Ground stations (`world/stations.py`, Svalbard & Punta Arenas in `missions/sso.toml`) with hand-coded WGS84 `geodetic_to_ecef`, ENU elevation/azimuth/range/Doppler, pass prediction verified against `skyfield`, and `+25 W` X-band transmitter power + thermal load during X-band passes.

### Changed

- Web console greys are slightly darker, and the globe takes its colours from the `--globe-*` variables in `styles.css`, which update live under `just dev-web`.
- Limit events are now one per limit and carry the reading that crossed it (`limit` field in the `Event` packet), so two limits tripping in the same second are both reported.
- The onboard event log drops routine events before alarms when full, with half the log kept for the newest events either way.
- `just check` runs `pyright` over the Python code.
- `just run` and `just run-scenario` now build and serve the web console on <http://localhost:8765>; `just check` and CI also type-check and build it.

### Fixed

- A `DUMP_STORED` asking for a future time no longer stops later passes downloading: the checkpoint only moves with frames received.
- A broken time or position reading no longer stops the console server, which flies on from the last believable frame; a page that stops reading is disconnected so that it reconnects.
- Station names on the globe slide clear of the craft's name as it passes over.
- Bounded everything the console keeps: seen event keys in `GroundLink`, typed commands, and globe GPU memory, which is handed back on leaving the Orbit view. Chart history is only sent when it changes.
- Paged `DUMP_STORED` into 64-frame chunks with page-completeness retries, checkpointing per completed page, sorted deduplicated telemetry history, and 20 Hz ground link polling so full 512-frame recorder dumps never overflow UDP buffers even at 1000× warp.

### Removed

- Textual terminal UI (`ground/app.py`, `ground/map.py`, `ground/data/`, and `textual` dependency) ahead of building the Phase 3 TypeScript/React web console (`ground/web/`).

## 25/12/26

### Added

- Separated `ground` from `world` into three independent processes (`world/run.py` ↔ Rust `fsw` ↔ `ground/link.py`) streaming CCSDS packets over loopback UDP with per-APID sequence tracking and zero `Simulation` imports in `ground/app.py`.
- CCSDS 133.0-B-2 6-byte Space Packet Primary Headers (`protocol/generate.py`), ECI state vector and `event_count` in `Housekeeping`, `Command`/`CommandAck` packets, and generated event/limit constants.
- Headless LIVE warm-up (`start_live_session` in `world/sim.py`) running 5 orbits in lockstep with Rust `fsw` before display (~1 s startup), so LIVE mode starts mid-cycle with settled temperatures, discharging battery in eclipse, locked nodal period, and recent onboard events — completing Phase 2 (The Bus).
- Rust flight software autonomy (`fsw/src/thermal.rs`, `fsw/src/limits.rs`, `fsw/src/events.rs`, `fsw/src/bus.rs`): closed-loop hysteresis heater control (`5..8 °C` battery, `-5..-2 °C` tank), green/yellow/red limit monitors with deadband, fixed-size zero-heap event ring buffer, numeric `Event` packets over UDP, and live heater + event display in `ground/app.py`.
- Lumped-node thermal model (`world/thermal.py`) with Stefan–Boltzmann single-node steady-state verification and a 4-node coupled bus network (`bus`, `battery`, `panels`, `tank`) using altitude-dependent Earth view factor, wired through `Simulation` → Rust `fsw` → `ground` console.
- Reference spacecraft budget (`missions/spacecraft.toml`) grounded in published smallsat, NASA SOTA, AZUR, NIST, and Hall thruster figures.
- Battery charge (95%) and discharge (96%) efficiencies, warm-panel derating (92.5%), and an array ageing factor (1.0 when new) in `world/power.py`, bringing the flat-flying orbit average to ~150 W.
- Whole-craft energy balance test: over one orbit, heat absorbed minus heat radiated equals the change in stored heat and battery energy.

### Fixed

- Battery charge and discharge losses now warm the battery node instead of vanishing.

## 24/12/26

### Added

- Electrical power model (`world/power.py`) with cosine-law solar arrays, 1 kWh battery SoC, bus & heater loads, and shunt power, wired through `Simulation` → Rust `fsw` → `ground` console (`battery`, `arrays`, `load`, `net`), verified for exact energy conservation over an orbit.

## 23/12/26

### Added

- Lockstep UDP loop between Python (`world/link.py`, `world/sim.py`), Rust flight software (`fsw/src/bus.rs`, `fsw/src/main.rs`), and the Textual console (`ground/app.py`), with idempotent tick retries, idle timeout, WGS84 period tracking, and cross-process integration tests (`tests/test_udp_lockstep.py`, `Integration` CI job).

### Changed

- Switched flight software (`fsw/`) from C++23/CMake to Rust (Cargo, edition 2024, `unsafe_code = "forbid"`, `clippy`, `rustfmt`), updated `protocol/generate.py` to emit `fsw/src/packets.rs`, and replaced the C++ CI job with a Rust CI job.

## 22/12/26

### Added

- C++23 flight software build setup (`CMakeLists.txt`, `CMakePresets.json`, `.clang-format`, `.clangd`) with Clang, Ninja, ASan/UBSan, Catch2 tests, `just` recipes, and a parallel `C++` GitHub Actions CI job.
- Single-file packet schema (`protocol/packets.toml`) and Python/C++23 big-endian code generator (`protocol/generate.py`, `just gen-protocol`) with round-trip tests in both languages.

## 21/12/26

### Added

- J2 mean-element starting state and along-track rate (`j2_circular_orbit_state`, `j2_arg_lat_rate`), with a test that a LIVE restart matches a continuous run over a day.

### Changed

- `launch_epoch` is now `insertion_epoch`, the moment Kestrel crosses the equator northbound in its operating orbit, set to 07:56 UTC to suit a Vandenberg launch.
- `altitude_km` now sets the mean orbit size rather than the exact starting height.
- `rk4_step` requires an explicit force model, so J2 can't be dropped by accident.

### Fixed

- LIVE restarts drifted from a continuous run by about 490 km a day; now under 2 km.
- The 10:30 crossing is defined by the mean Sun rather than the true Sun, which had set the plane about 3 minutes off.
- The pole latitude test had a tolerance so wide that it could never fail.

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
