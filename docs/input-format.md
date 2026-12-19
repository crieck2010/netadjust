# Input format

A project is either a single JSON file or a CSV bundle (a folder with
`points.csv` and `observations.csv`, same field names as columns).

## Points

| field | meaning |
|---|---|
| `id` | point name (required) |
| `e`, `n` | approximate easting/northing (required for 2D) |
| `h` | approximate height (required for points used in height obs) |
| `fixed_e`, `fixed_n`, `fixed_h` | hold this coordinate fixed |

Approximations for free points should be within a metre or so of the final
values — the iteration is robust, but gross approximations slow convergence.
Fixed points define the datum: fix at least two points, or one point plus
an azimuth / enough coordinate observations.

## Observations

Common fields: `type`, `sigma` (linear observations, in project units).

| type | fields | notes |
|---|---|---|
| `distance` | `from`, `to`, `value`, `sigma` | horizontal distance |
| `angle` | `at`, `from`, `to`, angle value, `sigma_arcsec` | clockwise angle from backsight to foresight |
| `direction` | `at`, `to`, `setup`, angle value, `sigma_arcsec` | all directions with the same `setup` share one orientation unknown |
| `azimuth` | `from`, `to`, angle value, `sigma_arcsec` | |
| `coordinate` | `point`, `coord` (`e`/`n`), `value`, `sigma` | weighted prior on a coordinate |
| `height_diff` | `from`, `to`, `value`, `sigma` | h(to) − h(from) |
| `height` | `point`, `value`, `sigma` | weighted height prior |
| `gps_vector` | `from`, `to`, `d_e`, `d_n`, `d_h`, `cov` | GNSS baseline; see below |

Angle values: give exactly one of `value_deg` (decimal degrees),
`value_dms` (`"123-45-30.5"` or `"123°45'30.5\""`), or `value_rad`.
Angular sigmas: `sigma_arcsec` or `sigma_rad`.

## GNSS baseline vectors (`gps_vector`, v1.1)

A vector observation carries the observed coordinate differences from
one point to another and their full 3×3 covariance:

```json
{"type": "gps_vector", "from": "A", "to": "B",
 "d_e": 200.01, "d_n": 0.02, "d_h": 1.25,
 "cov": {"ee": 0.0001, "en": 0.0, "eh": 0.0,
         "nn": 0.0001, "nh": 0.0, "hh": 0.0004}}
```

`cov` holds the six unique terms of the covariance matrix of
(d_e, d_n, d_h); a plain list `[ee, en, eh, nn, nh, hh]` is also
accepted. In a CSV bundle, vectors go in an optional `vectors.csv`
with columns `from,to,d_e,d_n,d_h,cov_ee,cov_en,cov_eh,cov_nn,cov_nh,cov_hh`.

How a vector is used (spec Decision D1): the 2D adjustment uses the
(d_e, d_n) part weighted by the inverse of its 2×2 marginal covariance,
and the 1D adjustment uses d_h as a height difference with
sigma = √cov_hh. The height/horizontal cross-covariances (eh, nh) are
stored and are listed in the report as set aside by the 2D/1D split;
they are not silently discarded and will be used by a future combined
3D adjustment.

## STAR*NET .dat files (v1.1)

`netadjust adjust network.dat` (and the desktop app's Open dialog)
imports STAR*NET data files. Supported: `.UNITS`, `.ORDER`, `.ANGLES`
and `.INSTRUMENT` inline commands; `C`/`E` coordinate lines (a trailing
`!` holds coordinates fixed); `D` distances; `A` angles
(`A backsight-at-foresight`); `B` azimuths and quadrant bearings
(`N45-30-00E`, converted to azimuths); `M` direction lines (consecutive
lines from one station form a setup sharing an orientation unknown);
`L`/`HD` height differences; and `G`/`G2` GPS vector pairs (see the
user guide). Every line of the file is accounted for in an import
report — imported, converted (with the transformation or default sigma
named), or skipped with its line number. Records with no stated
precision use the file's instrument defaults or the documented
NetAdjust defaults (distance 0.005, angles 5 arcsec, level 0.003) and
are flagged as converted; a GPS vector without covariance data is
reported unimportable rather than given an invented covariance.

## Outputs

- `*-report.txt` / `*-report.html` — full report: summary, global test,
  adjusted coordinates with sigmas and 95% ellipses, residual table with
  redundancy and w-test flags, warnings.
- `*-adjusted.csv` — machine-readable adjusted coordinates.

Created 2026-10-29 · accompanies NetAdjust v0.1.0
