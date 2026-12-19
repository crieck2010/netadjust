"""A mixed worked example: total-station observations plus GNSS vectors.

Same braced-square geometry as the bundled example, but the ties to the
centre point E come from GNSS baseline vectors (with a realistic
correlated covariance) while the perimeter is conventional total-station
data. True coordinates are exact; observations carry small deterministic
perturbations, and the free points' approximations are offset by ~5 cm.
"""

from __future__ import annotations

import math

from .angles import RAD_PER_ARCSEC, azimuth_rad
from .example import TRUE
from .models import (
    AngleObs,
    AzimuthObs,
    DistanceObs,
    GpsVectorObs,
    HeightDiffObs,
    Point,
    Project,
)

# (ee, en, eh, nn, nh, hh): sigma_E = sigma_N = 8 mm, rho_EN = 0.25,
# sigma_H = 15 mm, small height cross-correlations.
VECTOR_COV = (6.4e-5, 1.6e-5, 8.0e-6, 6.4e-5, -6.0e-6, 2.25e-4)

_DIST_PERT = [0.005, -0.006, 0.004, 0.007]  # perimeter distances A-B, B-C, C-D, D-A
_ANG_PERT = [4.0, -5.0, 5.0, -4.0]          # corner angles at A, B, C, D (arcsec)
_VEC_PERT = [(0.006, -0.005, 0.008), (-0.007, 0.004, -0.006), (0.005, 0.007, 0.005)]


def mixed_example_project() -> Project:
    proj = Project(name="Example (mixed): total station + GNSS vectors", units="m")
    for pid, (e, n, h) in TRUE.items():
        fixed = pid in ("A", "B")
        off_e, off_n = (0.0, 0.0) if fixed else (0.05, -0.04)
        proj.points[pid] = Point(
            id=pid, e=e + off_e, n=n + off_n, h=h + (0.0 if fixed else 0.02),
            fixed_e=fixed, fixed_n=fixed, fixed_h=(pid == "A"),
        )

    perimeter = [("A", "B"), ("B", "C"), ("C", "D"), ("D", "A")]
    for i, (f, t) in enumerate(perimeter):
        fe, fn, _ = TRUE[f]
        te, tn, _ = TRUE[t]
        dist = math.hypot(te - fe, tn - fn) + _DIST_PERT[i]
        proj.observations.append(DistanceObs(f, t, dist, sigma=0.005))

    corners = [("A", "D", "B"), ("B", "A", "C"), ("C", "B", "D"), ("D", "C", "A")]
    for i, (at, frm, to) in enumerate(corners):
        ae, an, _ = TRUE[at]
        az_f = azimuth_rad(TRUE[frm][0] - ae, TRUE[frm][1] - an)
        az_t = azimuth_rad(TRUE[to][0] - ae, TRUE[to][1] - an)
        val = (az_t - az_f) % (2 * math.pi) + _ANG_PERT[i] * RAD_PER_ARCSEC
        proj.observations.append(
            AngleObs(at, frm, to, val, sigma=5.0 * RAD_PER_ARCSEC))

    az_ab = azimuth_rad(TRUE["B"][0] - TRUE["A"][0], TRUE["B"][1] - TRUE["A"][1])
    proj.observations.append(
        AzimuthObs("A", "B", az_ab + 2.0 * RAD_PER_ARCSEC, sigma=3.0 * RAD_PER_ARCSEC))

    # GNSS vectors tie E to A, C and D.
    for i, (f, t) in enumerate((("A", "E"), ("C", "E"), ("D", "E"))):
        de = TRUE[t][0] - TRUE[f][0] + _VEC_PERT[i][0]
        dn = TRUE[t][1] - TRUE[f][1] + _VEC_PERT[i][1]
        dh = TRUE[t][2] - TRUE[f][2] + _VEC_PERT[i][2]
        proj.observations.append(GpsVectorObs(f, t, de, dn, dh, VECTOR_COV))

    dh = [("A", "B", 0.002), ("B", "C", -0.003), ("C", "D", 0.001), ("D", "A", -0.002)]
    for f, t, pert in dh:
        proj.observations.append(
            HeightDiffObs(f, t, TRUE[t][2] - TRUE[f][2] + pert, sigma=0.003))
    return proj
