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

## Words

| Word | Meaning |
| --- | --- |
| **Ascending node** | Where the orbit crosses the equator going north. |
| **Insertion epoch** | When the simulated orbit begins, at the ascending node. |
| **Precession** | The slow turning of the orbital plane. |
| **Mean** | The smooth, averaged orbit. Easy to jump forward in time. |
| **Osculating** | The exact orbit at this instant, wobble included. What RK4 needs. |
| **Eclipse** | Kestrel is inside Earth's shadow, for about 35 minutes of each orbit. |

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

## The maths

### Gravity

$$\mathbf a = -\frac{\mu}{r^3}\,\mathbf r$$

An inverse square law. The extra $r$ turns the position $\mathbf r$ into a unit vector.
J2 adds up to 0.14% on top, depending on latitude.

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

## How it fits together

```text
mission file      insertion epoch, altitude, inclination, LTAN
     ↓
starting orbit    LTAN → RAAN, then drift forward to now (LIVE)
     ↓
position          j2_circular_orbit_state
     ↓
every second      rk4_step with gravity_accel
     ↓
display           ECI → ECEF → latitude, longitude, altitude, eclipse
```

| File | Job |
| --- | --- |
| `world/constants.py` | Fixed numbers |
| `world/orbit.py` | Gravity, orbits, stepping |
| `world/frames.py` | ECI to latitude and longitude |
| `world/sun.py` | Sun position and eclipse |
| `world/sim.py` | Mission file, clock, and the loop |
