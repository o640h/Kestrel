"""Physical constants in SI units."""

MU_EARTH: float = 3.986004418e14  # Earth's gravitational parameter GM (m^3 / s^2)
R_EARTH: float = 6_378_137.0  # WGS84 equatorial radius (m)
J2_EARTH: float = 1.08262668e-3  # WGS84 J2 zonal harmonic (equatorial bulge, dimensionless)

WGS84_F: float = 1.0 / 298.257223563  # WGS84 flattening
WGS84_E2: float = WGS84_F * (2.0 - WGS84_F)  # first eccentricity squared
