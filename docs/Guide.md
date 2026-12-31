# Cheat Sheet

The terms, symbols and maths behind the code so far. Numbers are for Kestrel's 525 km orbit.

## Abbreviations

| Short | Stands for | Meaning |
| --- | --- | --- |
| **ECI** | Earth-Centred Inertial | Axes fixed to the stars. The physics runs here. |
| **ECEF** | Earth-Centred, Earth-Fixed | Axes that turn with the Earth. Used to find what is below. |
| **WGS84** | World Geodetic System 1984 | The standard squashed-sphere Earth, as used by GPS. |
| **GMST** | Greenwich Mean Sidereal Time | The angle Earth has turned relative to the stars. |
| **J2000** | Epoch of 1 January 2000, 12:00 | The zero point that days are counted from. |
| **RA** | Right Ascension | Longitude on the sky, measured from ECI's x axis. |
| **RAAN** | Right Ascension of the Ascending Node | Which way the orbital plane faces. |
| **LTAN** | Local Time of the Ascending Node | Local solar time below Kestrel as it crosses the equator northbound. |
| **SSO** | Sun-Synchronous Orbit | An orbit whose plane turns with the Sun, so LTAN stays the same. |
| **J2** | Second zonal harmonic | The size of Earth's equatorial bulge, about 0.001. |
| **RK4** | Runge-Kutta, 4th order | The method that steps the orbit forward in time. |
| **MET** | Mission Elapsed Time | Time since the insertion epoch. |
| **SoC** | State of Charge | How full the battery is, from 0 to 1. |
| **IR** | Infrared | Heat radiation. Earth gives it off day and night. |

## Words

| Word | Meaning |
| --- | --- |
| **Ascending node** | Where the orbit crosses the equator going north. |
| **Insertion epoch** | When the simulated orbit begins, at the ascending node. |
| **Precession** | The slow turning of the orbital plane. |
| **Mean** | The smooth, averaged orbit. Easy to jump forward in time. |
| **Osculating** | The exact orbit at this instant, wobble included. What RK4 needs. |
| **Eclipse** | Kestrel is inside Earth's shadow, for about 35 minutes of each orbit. |
| **Shunt** | To dump spare solar power when the battery is full. |
| **Node** | One part of Kestrel treated as having a single temperature. |
| **Albedo** | Sunlight reflected off Earth, about 30% of what arrives. |
| **Emissivity** | How well a surface radiates heat, from 0 to 1. |
| **Absorptivity** | How much sunlight a surface soaks up, from 0 to 1. |

## Symbols

| Symbol | In code | Meaning | Value |
| --- | --- | --- | --- |
| $\mu$ | `MU_EARTH` | $G$ × Earth's mass | 3.986 × 10¹⁴ m³/s² |
| $R_E$ | `R_EARTH` | Earth's equatorial radius | 6,378 km |
| $a$ | `a`, `semi_major_axis` | Orbit size, from Earth's centre | 6,903 km |
| $v$ | `v` | Orbital speed | 7.6 km/s |
| $T$ | `period_s` | Time for one orbit | 95.1 min |
| $n$ | `n` | Angular speed, $2\pi/T$ | 5,449° a day |
| $i$ | `inc` | Inclination: tilt from the equator | 97.5° |
| $\Omega$ | `raan` | RAAN: which way the plane faces | Turns 0.986° a day |
| $u$ | `arg_lat` | Argument of latitude: how far round the orbit, from the ascending node | 0° to 360° |

$i$ and $\Omega$ set the plane. $a$ sets the size. $u$ says where Kestrel is on it.

| Symbol | In code | Meaning | Value |
| --- | --- | --- | --- |
| $S$ | `SOLAR_CONSTANT_W_M2` | Sunlight power at Earth | 1,361 W/m² |
| $\theta$ | `cos_inc`, `cos_angle` (its cosine) | Angle between the Sun and straight out of the deck | 0° is face-on |
| $\sigma$ | `SIGMA` | Stefan-Boltzmann constant | 5.67 × 10⁻⁸ W/(m² K⁴) |
| $\varepsilon A$ | `..._eps_area_m2` | Emissivity × radiating area | 2.67 m² for the panels |
| $C$ | `..._capacity_j_k` | Heat needed to warm a node by 1 K | 65,000 J/K for the bus |
| $G$ | `g_bus_..._w_k` | Heat conducted per degree of difference | 0.85 W/K, bus to battery |
| $F$ | `view_factor` | How much of a downward-facing surface's view Earth fills | 0.85 |

## The maths

### Gravity

$$\mathbf a = -\frac{\mu}{r^3}\,\mathbf r$$

An inverse square law. The extra $r$ turns the position $\mathbf r$ into a unit vector.
J2 changes this by up to 0.28%: a little stronger at the equator, weaker at the poles.

`two_body_accel` · `j2_accel` · `gravity_accel`

### Speed and period

Gravity provides the centripetal acceleration:

$$\frac{v^2}{r} = \frac{\mu}{r^2} \quad\Rightarrow\quad v = \sqrt{\frac{\mu}{r}}, \qquad T = 2\pi\sqrt{\frac{a^3}{\mu}}$$

`orbital_period`

### Position on the orbit

Draw a circle, tilt it by $i$, then turn it by $\Omega$. Before the turn:

$$x = r\cos u, \qquad y = r\sin u\cos i, \qquad z = r\sin u\sin i$$

Velocity is the derivative of position.

`circular_orbit_state`

### Stepping forward

Sample the rate of change four times across the step, then take a weighted average:

$$\text{new} = \text{old} + \frac{\Delta t}{6}\,(k_1 + 2k_2 + 2k_3 + k_4)$$

`rk4_step`

### What the bulge does

**A steady drift.** The plane turns, and Kestrel runs slightly behind the simple $n$:

$$\dot\Omega = -k\,n\cos i, \qquad \dot u = n\,\bigl(1 + k\,(4\cos^2 i - 1)\bigr), \qquad k = \tfrac32 J_2\left(\frac{R_E}{a}\right)^2$$

At 97.5° the plane turns 0.986° a day, matching the Sun. That is what makes the orbit sun-synchronous.

`j2_nodal_precession_rate` · `j2_arg_lat_rate`

**A small wobble.** Kestrel crosses the bulge twice per orbit, so everything wobbles with $2u$:

$$\text{actual} = \text{mean} + \text{small number} \times \cos 2u \;\text{ (or } \sin 2u)$$

The height wobbles by about ±1.6 km.

`j2_circular_orbit_state`

### LTAN to RAAN

Earth turns 15° an hour, and the Sun is overhead at 12:00:

$$\Omega = \text{Sun's RA} + 15° \times (\text{LTAN} - 12)$$

For 10:30, the node sits 22.5° behind the Sun.

`mean_sun_ra` · `raan_for_ltan`

### Latitude and longitude

1. Turn ECI into ECEF by rotating through GMST.
2. Longitude is the angle around the axis, $\operatorname{atan2}(y, x)$.
3. Latitude and altitude come from a short loop, because Earth is not a perfect sphere.

`gmst_rad` · `eci_to_ecef` · `ecef_to_geodetic`

Altitude reads 531 to 549 km, not 525, mostly because Earth is about 21 km thinner at the poles.

### Eclipse

Earth's shadow is treated as a cylinder. Kestrel is in eclipse when it is both:

- on the far side of Earth from the Sun
- less than $R_E$ from the line through Earth and the Sun

`sun_direction_eci` · `is_in_eclipse`

### Solar power

The cells catch less light the more the Sun is tilted away from them:

$$P = P_\text{peak}\cos\theta$$

It is zero in eclipse, and when the Sun is behind the deck. $P_\text{peak}$ is 530 W × 0.925 for warm cells, so about 490 W when new.
Flying flat, that averages about 150 W over an orbit.

`nadir_deck_normal` · `solar_array_power`

### Battery

Whatever the loads don't use goes into the battery, and the battery covers any shortfall. Both directions lose a little:

$$\text{charging: } \Delta E = 0.95\,(P_\text{array} - P_\text{load})\,\Delta t \qquad \text{discharging: } \Delta E = -\frac{P_\text{load} - P_\text{array}}{0.96}\,\Delta t$$

The lost energy warms the battery. Once the battery is full, spare power is shunted and warms the panels.

`step_power`

### Heat radiated

Everything radiates heat, and hot things radiate far more. $T$ is in kelvin:

$$Q_\text{out} = \varepsilon A\,\sigma T^4$$

A node settles where heat in equals heat out:

$$T = \left(\frac{Q_\text{in}}{\varepsilon A\,\sigma}\right)^{1/4}$$

`radiated_power_w` · `steady_state_temp_k`

### Temperature change

$$\Delta T = \frac{Q_\text{in} - Q_\text{out}}{C}\,\Delta t$$

A big $C$ and a small $\varepsilon A$ make a node slow to change. That is why the bus moves by about 1 °C over an orbit while the panels swing by over 100 °C.

`step_node`

### Four linked nodes

The bus sits in the middle, joined to the battery, panels and tank. Heat flows from warm to cool:

$$Q = G\,(T_\text{bus} - T_\text{node})$$

| Node | Heated by |
| --- | --- |
| **Panels** | Sunlight not turned into used electricity, Earth's IR and albedo on the wing underside, the bus |
| **Bus** | Its own electronics, Earth's IR |
| **Battery** | The bus, its heater, its own charge and discharge losses |
| **Tank** | The bus, its heater |

`step_thermal`

### Checking nothing is lost

Over any stretch of time, for the whole craft:

$$\text{heat absorbed} - \text{heat radiated} = \text{change in stored heat} + \text{change in battery energy} + \text{energy sent by radio}$$

The X-band transmitter sends 2 W away as radio waves during passes. The rest of its power becomes heat.
If this doesn't balance, some energy has been dropped or counted twice.

`test_whole_craft_energy_balances_over_one_orbit`

## How it fits together

```text
mission file      insertion epoch, altitude, inclination, LTAN
     ↓
starting orbit    LTAN → RAAN, then drift forward to now (LIVE)
     ↓
position          j2_circular_orbit_state
     ↓
every second      rk4_step with gravity_accel, then step_power and step_thermal
     ↓
fsw               sensor readings out, housekeeping and heater commands back
     ↓
display           ECI → ECEF → latitude, longitude, altitude, eclipse, plus power and temperatures
```

| File | Job |
| --- | --- |
| `world/constants.py` | Fixed numbers |
| `world/orbit.py` | Gravity, orbits, stepping |
| `world/frames.py` | ECI to latitude and longitude |
| `world/sun.py` | Sun position and eclipse |
| `world/power.py` | Solar arrays, battery and loads |
| `world/thermal.py` | Temperatures of the four nodes |
| `world/link.py` | Starts fsw and exchanges packets with it |
| `world/sim.py` | Mission file, clock, and the loop |
