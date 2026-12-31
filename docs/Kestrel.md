

A smallsat in a sun-synchronous orbit at ~525 km that maps coastal "blue carbon" habitats (seagrass, kelp, mangroves). It runs itself between ground contacts, and moves its own orbit to catch the passes it's asked for. It should feel like a real spacecraft that's up there right now: only the hardware is missing.

It starts as a basic satellite and grows: power, thermal, comms, propulsion, a mission, attitude. Optional branches later take it further, such as dropping to very low orbit (VLEO, ~250 km), where drag becomes the main problem. Each step is planned so it doesn't block the next, and each branch is optional.

## Ground Rules

- Learning project. Mostly handwritten code, with AI assistance. I write fsw myself and use AI to explain and review it.
- fsw is C++20 (it began in Rust and was ported during Phase 3). world is Python. ground is Python with a thin TypeScript/React web console, which replaced the Textual terminal UI of Phases 1–2.
- Hand-code the physics. Libraries (`scipy`, `pymsis`, `skyfield`) appear **only in tests**, as reference answers my code must match.
- fsw has no external dependencies: matrix maths is hand-written with fixed sizes, so it never allocates on the heap, and so are the estimators.
- Every phase ends with a check against something known, **and something new on screen**.
- Plan one phase at a time. The appendix is the vision, not a contract.
- Keep options open: nothing in the core may assume a particular altitude, shape or thruster.

## Development

Linux is the primary environment, developed natively. WSL2 on the Windows desktop if needed. No Docker or dev container for now.

| Job                         | Tool                                                    |
| --------------------------- | ------------------------------------------------------- |
| Editor                      | Zed with clangd, Python and Ruff                        |
| Compiler and build          | GCC, CMake and Ninja                                    |
| C++ hygiene                 | `clang-format`, `clang-tidy`, warnings as errors        |
| Memory and UB bugs          | ASan + UBSan, and bounds checks in every build          |
| Python                      | uv, Ruff, pytest                                        |
| C++ tests                   | CTest                                                   |
| Commands                    | `just`                                                  |
| Source and CI               | Git, GitHub Actions                                     |

```
kestrel/
  fsw/        C++20 (CMake)
  world/      Python
  ground/     Python, with the web console in ground/web (TypeScript)
  protocol/   packet definitions + generator
  missions/
  tests/      cross-process tests
  pyproject.toml  justfile
```

- Debug builds by default; `just build-fsw release` for an optimised one.
- `just run`, `just test`, `just check`.
- CI calls the same commands, so its failures can be reproduced locally.

## Roadmap

Until Phase 7, pointing is assumed perfect: Kestrel points wherever its mode says.

### Phase 1: First Light

A satellite that exists, live in the terminal. One Python process; fsw arrives in Phase 2.

- Two-body RK4 with a fixed step.
- Mission clock: LIVE (placed at real UTC from the insertion epoch) or SCENARIO (fixed start, time warp).
- Hand-coded Sun position, cylindrical eclipse.
- Textual dashboard: UTC and mission elapsed time, lat/lon/alt, sunlit or eclipse, ASCII ground track.
- [x] **Done when:** the period matches $2\pi\sqrt{a^3/\mu}$, energy drift over 1,000 orbits is within tolerance, the Sun position matches `skyfield`, a SCENARIO runs smoothly at 1× and 1000×, and restarting LIVE puts Kestrel consistently further along the same orbit.

### Phase 2: The Bus

The housekeeping a real bus reports, with the first real flight software.

- J2 and sun-synchronous behaviour at 525 km, first, because power and thermal depend on realistic eclipses.
- Split fsw into its own process, linked to world (Python) over UDP, with world as the master clock, in lockstep with fsw. Ground runs inside world's process, with the link always up, until Phase 3.
- Packets defined in one file, which generates the C++ and Python code. Serialised field by field, never as raw memory structs.
- world: arrays (Sun angle), battery state of charge, loads, and thermal (one node first, then bus, battery, panels and propellant tank).
- fsw: heater control, housekeeping telemetry with green/yellow/red limits, and an event log.
- ground: displays the telemetry and the log.
- Warm-up: start near settled temperatures and run 5 orbits headless before display, so battery and temperatures start mid-cycle.
- [x] **Done when:** precession matches the analytic rate, the orbit keeps its 10:30 crossing over 30 days, energy balances over an orbit (in = out + change in stored), thermal steady states in full Sun and full eclipse match a hand calculation, limit crossings appear in the log, a LIVE start in eclipse shows a discharging battery and cold panels, packets round-trip between fsw and Python, and the same scenario gives identical runs.

### Phase 3: Talking to It

Becomes an ops console.

- CCSDS Space Packet headers on the generated packets.
- Split `ground` out from `world` into its own process, and move from the Textual TUI to a thin TypeScript/React web console (3D globe, live/stale telemetry, sparklines with dump gaps, pass table, event log and command console).
- Ground stations, acquisition and loss of signal, pass schedule.
- Live telemetry in contact, marked stale outside it.
- Onboard recorder, dumped at each pass.
- Commands with acknowledgements.
- fsw saves and restores its own state.
- LIVE snapshots (world and fsw) every few minutes and on exit, and catch-up on start with fsw running. Ground opens on last-known telemetry.
- [x] **Done when:** CCSDS packets round-trip in tests, AOS/LOS times match `skyfield`, packets only flow in contact, the same scenario gives identical runs, and after a restart the event log shows what fsw did while the app was closed.

### Phase 4: Real Orbit

The orbit behaves like a real one.

- Atmosphere: exponential bands first, then F10.7 and Ap inputs. Valid from ~150 to ~1,000 km, so a later VLEO branch needs no new model.
- Drag from the plate geometry, and slow unpowered decay.
- Synthetic space weather, `TRIGGER_STORM` from ground.
- fsw onboard propagator in C++.
- New events: storm detected and passed, onboard propagator drifting from GNSS.
- [ ] **Done when:** density follows `pymsis` from 200 to 600 km, unpowered decay matches a published lifetime estimate, and fsw's propagator matches world's back-to-back under the same force model.

### Phase 5: Propulsion and Propellant

Kestrel can move itself, and propellant is a resource to manage.

- Thruster as an interface (thrust, power and mass flow from throttle and environment), with a Hall thruster as the first implementation.
- Krypton tank: mass, pressure from temperature, linked to the thermal model.
- Onboard propellant gauging.
- Orbit raising from the rideshare drop-off altitude, station-keeping within a band, a Δv ledger, a propellant forecast.
- New events: burn started, finished and aborted (with Δv and propellant used), altitude band reached or left, propellant low, gauge disagreement.
- [ ] **Done when:** raising from 500 to 525 km uses the Δv a low-thrust spiral predicts (the difference in circular speeds, ~14 m/s), propellant use matches the rocket equation, and the gauge's error grows sensibly as the tank empties.

### Phase 6: The Mission

The reason it's up there.

- Manoeuvres: altitude changes, and lower, drift, climb back to shift ground-track timing.
- Planner: intent commands, plans and reasoned refusals that state their Δv and propellant cost.
- Blue carbon sites, tides, clouds, imaging constraints.
- A toy habitat-map product. Modes.
- Downlink at real speeds, using the rates in `missions/spacecraft.toml`:
  - **data budget:** each pass carries its rate × time in contact. At 140 Mbps, a 5-minute X-band pass brings down ~5 GB, about 3 minutes of imaging.
  - **image storage:** fills as Kestrel images and empties as data is received on the ground.
  - **download queue:** ordered by priority, and carries on over several passes when one is not enough.
  - **on screen:** a progress bar for each image, with its size, speed and time left, plus how full storage is.
  - **optional:** a rate that changes with distance and elevation.
- New events: mode changed, plan accepted, refused, step started and completed, image taken or skipped, each with its reason code.
- [ ] **Done when:** an `OBSERVE` request becomes a feasible plan with its cost, executes, and the image arrives over one or more passes, at the speed the link allows.

### Phase 7: Attitude

Which way Kestrel points now matters, along with the trade-offs between power, imaging, downlink and drag.

- New events, added with the sub-step that needs them: pointing gained and lost, wheel saturating, momentum dump started and finished, detumbled, sensor rejected by the filter.
- **7a Rigid body:** quaternion and angular velocity, Euler's equation, RK4 at 10–20 Hz, quaternion renormalised every step.
  - [ ] **Done when:** torque-free motion conserves angular momentum and energy, and a spin about the intermediate axis flips (the Dzhanibekov effect).
- **7b Disturbance torques:** gravity gradient, residual magnetic dipole, and aerodynamic torque from the plate model.
  - [ ] **Done when:** each torque matches a hand calculation for a simple attitude, and with control off the level flat shape slowly topples onto its edge under gravity gradient. Gravity gradient should dominate at 525 km; aerodynamic torque should take over below ~350 km.
- **7c Wheels and control:** reaction wheels with torque and momentum limits, PD control on the quaternion error.
  - [ ] **Done when:** it slews to a target and settles inside the pointing limit.
- **7d Magnetics:** tilted dipole field, magnetorquers, B-dot detumble, momentum dumping.
  - [ ] **Done when:** it detumbles after deployment and wheel momentum stays bounded over days.
- **7e Estimation:** truth plus noise first, then TRIAD (Sun sensor and magnetometer) for Safe, then an MEKF fusing gyros and star tracker.
  - [ ] **Done when:** the filter's error stays inside its own predicted uncertainty.
- **7f Pointing modes:** NADIR (flat, nose forward: cells up, imager down), TARGET (slew toward a site), SUN (tilt the deck to the Sun to charge), and for drag EDGE-ON and PITCH-UP.
  - [ ] **Done when:** the planner schedules modes, and their costs in power, wheel momentum and drag show up in telemetry.

### Phase 8: Faults and Space Weather

- New events: fault detected, each response step taken, recovered, Safe entered and left.
- [ ] **Done when:** the fault table is implemented and every fault can be injected from ground.

### Branches

Optional, in any order, once the core (roughly Phases 1–6) works. Each is mostly a change to the mission file plus new behaviour, not a rewrite.

- **VLEO:** park at ~300 km and dive to ~250 km.
  - Drag becomes the main problem: constant altitude hold, propellant-limited lifetime, storms that can bring Kestrel down, differential drag, park high and dive to image, an upper-atmosphere density science product.
  - Mission file changes: altitude, a bigger tank, heavy equipment moved forward so the craft weathervanes into the airflow. Same shape.
  - [ ] **Done when:** Kestrel holds 250 km through a simulated year of average conditions, and a storm scenario is survived, or lost for reasons the event log makes clear.
- **Air-breathing thruster** (needs VLEO): a second thruster implementation. Same mission, tank never runs out: how much longer does it live?
- **Conjunction screening** against the real catalog from CelesTrak, with avoidance manoeuvres.
- **Live space weather** from NOAA's Space Weather Prediction Center.
- **Publish a TLE** fitted from Kestrel's state so it shows up in real tracking tools like Gpredict.
- **Yamcs** as an alternative ground system.
- **Monte Carlo lifetime runs** (headless).

## Keeping Options Open

Rules that keep branches cheap later:

- **Altitude is a parameter.** No constants tied to 525 or 250 km. The atmosphere model covers both.
- **Forces are pluggable.** Acceleration is a sum of terms (gravity, J2, drag, thrust), each switchable.
- **The thruster is an interface.** Hall first; air-breathing or others implement the same calls.
- **Geometry is data.** One plate file feeds drag, power, thermal and attitude.
- **The mission file holds the choices:** orbit, spacecraft, tank size, ground stations. Baseline SSO and VLEO are two mission files.
- **Telemetry is defined in one file,** which generates both languages, so adding a channel doesn't touch the transport.

If something gets too complicated, each piece has a simpler stand-in:

| If this gets too much | Fall back to |
| --- | --- |
| VLEO branch | Stay at 525 km SSO |
| Attitude dynamics | Perfect pointing per mode |
| MEKF | Truth plus noise |
| F10.7 and Ap atmosphere | Exponential bands |
| Full-fidelity catch-up | Analytic jump plus warm-up |
| CCSDS packets | The generated packets with my own header |

## Live Mode

Starting the app should feel like reconnecting to a satellite that never stopped flying.

| Mode | Clock | Warp | Purpose |
| --- | --- | --- | --- |
| LIVE | Locked to real UTC | 1× only | The persistent mission |
| SCENARIO | Fixed start and seed | 10×–1000×, or headless | Tests, reproducible bugs, what-ifs |

- **Insertion epoch:** the mission file holds the moment Kestrel enters its operating orbit, crossing the equator northbound, along with its mean orbital elements. Kestrel has "been flying" since then.
- **First start, jump to now:**
  - Advance the orbital elements analytically using J2's steady drift rates (two-body only in Phase 1).
  - Assume altitude was held in its band.
  - Estimate propellant from days since insertion × average usage.
  - This is instant, and consistent: restart five minutes later and Kestrel is five minutes further along the same orbit.
- **Warm-up:** start near settled temperatures and run 5 orbits headless before showing anything, so battery and temperatures are already mid-cycle. Connect during eclipse and the battery is already discharging.
- **Snapshot on exit, catch-up on start:**
  - Load the last state and run headless to now, **with fsw running**, so autonomy keeps working while the app is closed.
  - Short gaps run at full fidelity. Long gaps (weeks) fall back to the analytic jump plus warm-up.
- **Connect like an operator:**
  - Ground opens on last-known telemetry, marked stale, with the time to the next pass.
  - At AOS, live data arrives along with the stored-data dump and the event log of what happened while you were away.
- **Fork:** copy the live state into a SCENARIO to rehearse a manoeuvre at warp before commanding it for real.
- **Optional:** a low-rate beacon relay, for when waiting for passes gets boring.

## Simulation Timing

The orbit does not need to be integrated at 50 Hz: a 1 s RK4 step is already far more accurate than needed for a 95-minute orbit. What matters is that the world steps in **fixed** increments, and time warp changes how many steps run per wall-clock second, never their size. A changing step size would make a 1× run and a 1000× run diverge, which breaks reproducibility.

| Loop | Rate (simulated time) |
| --- | --- |
| World: orbit, power, thermal, propellant | 1 s fixed step |
| World: attitude dynamics (Phase 7+) | 10–20 Hz, only when attitude is modelled |
| fsw: navigation, power, thermal, propulsion | 1 Hz |
| fsw: attitude control (Phase 7+) | 10 Hz |
| fsw: planner | Every 10–60 s, plus on events |
| Ground display | ~4 Hz of **wall-clock** time, whatever the warp |

- **Warp (SCENARIO only):** 1000× means 1,000 world ticks per wall-clock second. At high warp with attitude on, drop to ideal pointing ("on rails") or cap the warp.
- **Lockstep:** world sends each tick, and fsw answers before world moves on. Otherwise UDP timing leaks into results and runs stop being identical.
- **Headless mode:** no pacing, as fast as the CPU allows, for tests and lifetime runs.
- **world hot loop:** plain floats and tuples. NumPy on 3-element vectors is several times *slower* than plain Python. Use NumPy for analysis and tests.
- **fsw:** fixed timestep and no heap allocation after startup.

## Ground Display

Monochrome dark ops console: calm alignment, high information density, and colour reserved for state and warnings.

- **Phases 1–2 (Textual TUI):** a lightweight terminal console with quiet columns, lowercase dim labels, near-white values, and a flat Natural Earth braille ground track. Removed once the web console replaced it.
- **Phase 3+ (Web console):** a thin TypeScript/React frontend driven by telemetry and commands over WebSocket from the `ground` process (no physics in the browser):
  - **Centre:** 3D dark globe with city lights, orbit arc, ground station links, and pass footprints.
  - **Left rail:** compact subsystem readouts (orbit, ECI state vector, power, thermal, propulsion, radio, flight software) with subtle range bars.
  - **Right panels:** upcoming pass schedule, smooth sparklines (battery, net power, bus/battery/panel/tank temperatures — showing explicit gaps while recorder dumps are in progress), 3D wireframe attitude view of the plate model (Phase 7), power-flow diagram, event log, and interactive command console.
- **Visual discipline (both UIs):**
  - Dim labels, near-white values, quiet units.
  - Stale values dim and show their age outside contact.
  - Amber for warnings, red only for alarms.

---

## Appendix: Vision and Reference

Everything below is where Kestrel is heading. Numbers are a strawman to tune as phases land.

### Mission

- **Orbit:** sun-synchronous at ~525 km (~97.5° inclination, ~95 min period, ~15 orbits a day), crossing the equator at **10:30 local time** for good coastal light. A typical rideshare drop-off is a little lower, so Kestrel raises itself into place.
- **Cost of that orbit:** ~35 min of every orbit in Earth's shadow.
- **Altitude is a dial:** higher means longer life; lower means sharper images and more drag. The VLEO branch turns that dial hard.
- **Fallback:** if power proves too tight, a dawn–dusk orbit has almost no eclipses (and suits a radar payload for ocean winds and currents instead).
- **Primary payload:** a multispectral imager for seagrass, kelp and mangroves, which store large amounts of carbon and are disappearing.
- **Imaging constraints the planner must satisfy:**
  - **daylight:** Sun high enough
  - **low tide:** within about ±1.5 h of low water
  - **cloud-free:** an onboard quick-look check before committing storage
  - **off-nadir angle:** within the pointing limit
- **Ground stations:** Svalbard, which sees most orbits, and Punta Arenas, which fills southern gaps. Real out-of-contact gaps remain.
- **Lifetime:** 5+ years at 525 km, then a de-orbit within 5 years of mission end (the FCC's 5-year rule).

### Orbit

Two-body gravity, plus J2 (Earth's equatorial bulge), which slowly rotates the orbital plane:

$$\dot\Omega = -\tfrac{3}{2} n J_2 (R_E/a)^2 \cos i$$

At ~97.5° and 525 km that rotation matches the Sun's apparent motion (0.9856°/day), which is what makes the orbit sun-synchronous. The same formula gives ~96.5° at 250 km.

### Atmosphere and Drag

$$D = \tfrac{1}{2}\rho v^2 C_D A, \quad C_D \approx 2.2 \text{ (deck facing the flow)}, \; \approx 3.4 \text{ (edge-on)}$$

Edge-on is higher for its frontal area because air also rubs along the long top, bottom and sides.

- **Density at 525 km:** roughly $10^{-13}$–$10^{-12}$ kg/m³ from solar minimum to maximum. Drag is tens of µN at most, and Kestrel decays a few km a year on average.
- **Density at 250 km (VLEO):** roughly $10^{-10}$ kg/m³, giving ~2.6 mN flying edge-on: about a hundred times more.
- **What moves it:**
  - the solar cycle, by several times over ~11 years
  - geomagnetic storms, within hours (the February 2022 storm brought down dozens of new Starlinks)
  - day and night: the night side is thinner
- **Model progression:** exponential bands, then F10.7 and Ap inputs, tested against NRLMSIS 2.0 via `pymsis`.

### Propulsion and Propellant

A Hall thruster on krypton, the same family Starlink flies (krypton first, argon on newer satellites).

$$\Delta v_{spiral} \approx |v_1 - v_2| \qquad m_p = m\left(1 - e^{-\Delta v / v_e}\right) \qquad P = \frac{T\, v_e}{2\eta}$$

- **Baseline Δv budget (525 km, 5 years):**

  | Item | Δv |
  | --- | --- |
  | Raise from ~500 km drop-off | ~14 m/s |
  | Station-keeping against drag | ~15 m/s |
  | Retasking manoeuvres | ~50 m/s |
  | Collision avoidance allowance | ~10 m/s |
  | Lower to ~350 km for fast re-entry | ~100 m/s |
  | **Total** | **~190 m/s, ~2.3 kg of krypton at $I_{sp} \approx 1000$ s** |

- **A ~5 kg tank** gives the baseline a wide margin. The VLEO branch needs ~12 kg, or ~17 L at 150 bar. Tank size is a mission-file setting.
- **The thruster has a minimum operating power** (~200 W), so it fires in bursts, mostly in sunlight.
- **The dynamic part:**
  - Tank mass, pressure and temperature evolve. Pressure follows tank temperature, so thermal and propulsion are coupled. Ideal gas first, real-gas correction later.
  - fsw can't see the tank's contents directly. It estimates them from pressure and temperature (PVT gauging), and that estimate gets worse as the tank empties, as on real spacecraft.
  - Falling mass changes the ballistic coefficient, so the same drag decelerates Kestrel more as it empties.
  - The planner quotes every manoeuvre in Δv and propellant.
- **Choice of propellant:** krypton by default. Argon (cheaper, lower $I_{sp}$) or xenon (best $I_{sp}$, expensive) as mission-file options.

### Moving the Orbit

Costs at 525 km:

| Change | Cost | Notes |
| --- | --- | --- |
| Altitude | Cheap: ~5.5 m/s per 10 km | Low thrust spirals the orbit up or down |
| Ground track timing | Cheap: the main retasking lever | 10 km lower shortens the period ~12 s, shifting the ground track ~85 km/day at the equator. Lower, drift, climb back: ~11 m/s. |
| Inclination | Expensive: ~133 m/s per degree | Avoid |
| Orbital plane | Cheap but slow | Differential J2 precession: 20 km lower gains only ~0.01°/day |

### Branch: VLEO

Park at ~300 km, dive to ~250 km for worthwhile targets. What changes down there:

- **Drag make-up dominates:** holding 250 km costs ~620 m/s per year at average density, or ~8 kg of krypton. Near solar maximum it's about three times that. Precedents: ESA's GOCE (~255 km, 2009–13) and JAXA's SLATS (down to ~167 km, 2017–19).
- **Why park high:** at ~300 km drag is roughly a third as strong, so waiting there is cheap.

  | 200 W thruster, 12 kg of krypton | Average density | Near solar maximum |
  | --- | --- | --- |
  | Parked at 300 km: thruster firing | ~10% of the time | ~31% |
  | Parked at 300 km: krypton lasts | ~4.4 years | ~1.4 years |
  | Held at 250 km: thruster firing | ~30% of the time | ~93%, more power than the cells make |
  | Held at 250 km: krypton lasts | ~1.5 years | ~6 months |

- **Diving:** drag lowers Kestrel for free. Climbing back to 300 km costs ~29 m/s, or ~0.4 kg of krypton.
- **Tank:** 12 kg fits the current duct as two slim cylinders (~61% full) and makes the craft ~130 kg wet. A thicker duct would hold more, but adds drag.
- **Roll for power:** between images, roll about the nose to lean the deck towards the Sun. The nose stays in the airflow, so drag barely changes, and end-of-life power rises from ~130 W to ~165–180 W. Holding 250 km needs ~140 W, so it depends on this.
- **Solar maximum:** stay at 300 km or climb. Holding 250 km through it would take a ~400 W thruster and a dawn–dusk orbit, whose light is poor for imaging.
- **To check in Phase 4:** these figures use rough densities, so redo them with the real atmosphere model.
- **Costs are counted in days of life,** at ~4 m/s of drag make-up per week at 300 km and ~12 m/s at 250 km. The planner says how many days each request costs.
- **A live lifetime forecast** updates continuously and drops during storms.
- **Storm drama:** a storm raises density beyond what the thruster can match at its power limit. Kestrel starts falling, burning propellant fast, and survives on margin and good decisions.
- **Propellant-free levers:**
  - **Differential drag:** more frontal area sinks Kestrel faster. A lower orbit has a shorter period, so it also moves Kestrel *ahead* along its track.
    - Dropping and phasing are free. Climbing back still needs the thruster, so a lower, drift, climb back retask costs roughly half as much.
    - It can't change inclination or the orbital plane.
    - It works at 525 km too, but takes weeks to months. Planet phases its imaging constellation this way.
  - **Pitch as the drag control:** fly edge-on for low drag (~0.25 m²), or pitch the nose up so the flow meets the whole deck (~2.1 m², about 5× the drag). Angles in between give graded drag. There's no array drive, so this trades directly against pointing the cells at the Sun and the imager at the ground.
  - **Holding pitch-up** fights aerodynamic torque, which fills the wheels faster than magnetorquers can dump, so it's done in bursts.
- **Secondary science:** upper-atmosphere density, which comes free because the drag controller has to estimate it anyway.

### Power, Thermal, Attitude, Contact

- **Power:**
  - Earth's shadow as a cylinder, optionally upgraded to a cone with a penumbra.
  - Arrays, battery state of charge, and loads.
  - The thruster is the biggest load when firing.
  - The cells are fixed to the deck, so power depends on attitude.
- **Thermal:**
  $$m c\,\dot T = Q_{sun} + Q_{albedo} + Q_{IR} + Q_{internal} - \varepsilon \sigma A T^4$$
  - Absorbed sunlight, reflected sunlight from Earth, Earth's infrared, internal heat, radiated away.
  - The eclipse cycle swings temperatures; heaters keep the battery and tank in range, at a power cost.
- **Attitude:**
  - Quaternions, reaction wheels, and magnetorquers for dumping momentum.
  - At 525 km gravity gradient and magnetic torques dominate. Aerodynamic torque takes over in VLEO.
  - Solar radiation pressure is small at both altitudes.
- **Contact:**
  - A station sees Kestrel above an elevation mask of 5–10°.
  - Passes last up to ~10 minutes at 525 km.

### Pointing Trade-offs

The planner can't satisfy all of these at once. Those trade-offs are where the interesting decisions come from.

| Needs | Wants |
| --- | --- |
| Thrusting | Body along the velocity |
| Power | Deck (cells) toward the Sun |
| Low drag (mainly VLEO) | Edge-on, nose into the airflow |
| Differential drag (mainly VLEO) | Pitched up, deck into the airflow |
| Imaging | Underside toward the ground (the natural flat attitude), or slewed toward a target |
| Downlink | Antenna toward the ground station |
| Thermal | Battery and tank shaded or sunlit as needed |

### Geometry and Aerodynamics

There's no CAD model, and none is needed. Kestrel's shape is a list of flat plates in a data file (`geometry.toml`). Aerodynamic force and torque, frontal area, array output and sunlit faces for thermal all come from that list. The shape can be redesigned freely without touching the physics code.

Each plate has an area $A_i$, an outward normal $\hat n_i$ and a centroid $\mathbf r_i$, all in the body frame. Optionally it is a solar array, or rotates about an axis. With $\hat u$ the direction of Kestrel's velocity relative to the air, a plate is exposed when $\hat n_i \cdot \hat u > 0$:

$$\mathbf F_i = -\tfrac12 \rho v^2 C_D A_i (\hat n_i\cdot\hat u)\,\hat u, \qquad \boldsymbol\tau = \sum_i (\mathbf r_i - \mathbf r_{cm}) \times \mathbf F_i$$

- **Start simple:** force along the flow only, no plates shadowing each other. Later, add sideways (lift) forces with Sentman's free-molecular model, and shadowing.
- **Frontal area** is the same sum without the force, so Phases 4–6 can use the plate file for drag before attitude exists.
- **The centre of mass moves** as krypton is used, which shifts the aerodynamic torque.

**Design: flat wing.** One thin lifting-body plate whose whole top surface is solar array. One design for every orbit; only the mission file changes between SSO and VLEO.

- **Body:** a flat duct 1.2 m long × 0.7 m wide × 0.17 m thick, with a thin spine along the top. The front is a grille: a radiator and sensor bay at 525 km, and a real intake in the air-breathing branch.
- **Wings:** fixed, flush with the top deck, 2.0 m span. Leading edges swept back from the duct's front corners to the tips, with triangular fairings underneath. They fold down for launch and deploy once, during commissioning.
- **Cells:** the whole top deck, ~1.9 m² of cells, ~530 W facing the Sun when new and at 28 °C. That falls to ~490 W on a warm deck, and ~440 W after 5 years.
- **Placement:** imager window and X-band antenna on the underside, S-band and GNSS on the spine bump, thruster at the rear centre, star tracker on the spine looking up and away from the Sun. The body is thin, so the imager's telescope lies flat and looks down through a fold mirror.
- **Natural attitude:** flying flat, nose forward, the cells face up and the imager faces down. Power, imaging and low drag all want roughly the same attitude, which is why the shape works.
- **No moving parts:** there's no array drive. Power, drag and pointing are traded through attitude alone, which keeps fsw simpler and gives the planner real choices.
- **In SSO at 525 km:**
  - Flown flat all the time, the cells only see the Sun at an angle: ~150 W orbit average, ~135 W after 5 years.
  - Tilting the deck toward the Sun between imaging passes and burns raises that to ~300 W, about what a Sun-tracking array would give.
  - Aerodynamic torque is negligible at 525 km, so tilting costs only a little wheel momentum.
- **Gravity gradient:** a flat plate flying level is an unstable balance under gravity gradient: the torque tries to stand it on its edge. The torque is small at 525 km, but the attitude controller has to hold it.
- **In VLEO:**
  - Edge-on frontal area is ~0.25 m². Pitched nose-up, the flow meets the whole ~2.1 m² deck, about 5× the drag, which makes differential drag very effective.
  - For aerodynamic stability, keep heavy equipment forward so the centre of mass sits ahead of the centre of pressure. Check by tilting a few degrees and confirming the torque pushes back.

**A small geometry viewer** renders the plate file in 3D (orthographic projection, faces sorted back to front, shaded by a light direction). It reads the same plates the physics uses.

### Spacecraft Strawman

The detailed budget, with each number marked as published, calculated or estimated, is in `missions/spacecraft.toml`.

| Item | Value |
| --- | --- |
| Mass | ~120 kg wet (~130 kg for VLEO) |
| Propellant | Krypton: ~5 kg baseline, ~12 kg for VLEO |
| Geometry | Flat plates in `geometry.toml`: flat wing, 1.2 m long, 2.0 m span, ~0.2 m thick |
| Frontal area | ~0.25 m² edge-on, ~2.1 m² pitched up |
| Power | ~530 W peak from ~1.9 m² of deck cells (~490 W warm); ~150 W orbit average flown flat, ~300 W with Sun-pointing between tasks; ~1 kWh battery |
| Loads | Thruster ~200 W when firing, imager ~25 W while imaging, bus ~60–100 W, heaters as needed |
| Propulsion | Hall thruster, krypton tank with pressure and temperature sensors |
| Sensors | GNSS, star tracker, Sun sensors, magnetometer, gyros, accelerometer |
| Actuators | Reaction wheels, magnetorquers, thruster, one-time wing deployment |
| Comms | S-band commands and telemetry, X-band payload downlink, onboard recorder |

### Software

```
ground  <-UDP->  world  <-UDP->  fsw
```

- **world** holds the truth: orbit, atmosphere, Sun, tides, clouds and hardware physics. It also models the radio link, so ground packets only get through when a station can see Kestrel.
- **fsw** sees only sensor readings (with noise, bias and failures) and sends only actuator commands. It has to *estimate* its state, and it can be wrong.
- **ground** is a Python server with a web console: pass schedule, live or stale telemetry, stored-data dumps, commands with their responses, charts, and a 3D globe. All physics stays in Python; the browser only draws.
- **Languages:** world and ground are Python, fsw is C++20, over UDP sockets. The browser page is TypeScript, fed by ground over a WebSocket.
- **Runs:** a SCENARIO starts from a file (start time, initial orbit, solar activity, propellant load, random seed). LIVE starts from the insertion epoch and the last snapshot.
- **Tides and clouds** are synthetic: per-site tides from two harmonics (M2 at 12.42 h, S2 at 12.00 h) for a realistic spring–neap cycle, and per-site weather as a persistent random process.

### Modes

| Mode | Behaviour |
| --- | --- |
| Boot | Self-checks, then the previous mode or Safe |
| Safe | Sun-pointing, minimal loads, waiting for ground |
| Commissioning | Deploys the wings, checks subsystems one at a time, then raises to the operating orbit |
| Hold | Station-keeping within the altitude band |
| Manoeuvre | Carries out the plan's altitude and timing changes |
| Observe | Points the imager and checks for cloud over targets |
| Storm | Drops the payload, lowest-drag attitude, maximum thrust (mainly VLEO) |
| End of Life | Lowers the orbit for re-entry, then passivates |

### Autonomy

- **Commands carry intent.** The planner replies with a plan or a reasoned refusal (`OBSERVE site=<id> by=<utc>`, `SET_ALT_BAND`, `PLAN_QUERY`, `DUMP_STORED`). For example: `OBSERVE ACCEPTED plan=#14: lower 6 km over 3 d, pass 10:42 UTC at low tide, cost 7 m/s (0.09 kg Kr)`. In VLEO the reply adds days of life.
- **Fault handling:** limit and trend monitors, then a response ladder: retry, switch to the backup, change mode, go to Safe.
- **Event log:** every decision is logged with its reason. When it fills, routine events are overwritten before alarms.

### Faults

| Fault | Response |
| --- | --- |
| Geomagnetic storm | Storm mode (serious in VLEO, minor at 525 km) |
| Thruster fails to start | Restart, then replan without thrust, then Safe |
| Propellant gauge disagrees with usage history | Flag, widen margins, prefer the conservative estimate |
| Tank too cold or too hot | Heater control, limit thrusting |
| Temperature sensor fails | Red limit, that heater off: the bus alone keeps the battery and tank inside their limits |
| Power deficit or battery cell failure | Shed loads, cut thrust duty, replan |
| Wing fails to latch after deployment | Retry the release, then fly with reduced power and an offset centre of pressure |
| GNSS dropout | Propagate onboard while drag uncertainty grows |
| Wheel failure or wheels saturating | Three-wheel control, momentum dump with magnetorquers |
| Star tracker blinded | Fall back to Sun sensor, magnetometer and gyros |
| Clock drift | `TIME_SYNC`, timing margins |
| Clock reading lost | Count on from the last good time, one second per tick |
| Recorder full | Overwrite by priority |
| Propellant below de-orbit reserve | End of Life |

Ground-only test commands: `INJECT_FAULT`, `TRIGGER_STORM`, `SET_SOLAR_ACTIVITY`.

### Reading

- Curtis, *Orbital Mechanics for Engineering Students*: Phases 1 and 4.
- Vallado, *Fundamentals of Astrodynamics and Applications*: perturbations, atmosphere tables, passes.
- Gilmore, *Spacecraft Thermal Control Handbook*: Phase 2 thermal.
- Goebel and Katz, *Fundamentals of Electric Propulsion*: Phase 5 (free from JPL).
- Markley and Crassidis, *Fundamentals of Spacecraft Attitude Determination and Control*: Phase 7.
- Wertz et al., *Space Mission Engineering: The New SMAD*: power, mass and link budgets.
- CCSDS 133.0-B, *Space Packet Protocol*: Phase 3.
- ESA's GOCE material and JAXA's SLATS results: the VLEO branch.
