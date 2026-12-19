# Changelog

## [1.1.1] — 2026-12-18
Verification-pass release. The STAR*NET importer was checked against
documentation retrieved from MicroSurvey's own Import Guide and
helpdesk, and the engine was differentially tested against GNU Gama
2.33 (an independent adjustment engine). Findings and fixes:
- FIX (vendor semantics): the third field of an L/HD level record is
  the STAR*NET weighting value (distance between benchmarks or number
  of turns), not a standard error — the Import Guide's leveling pages
  show "L 33-34 0.10031 61" and "L BM1-BM2 1.4521 3". v1.1.0 used it
  as an absolute sigma. It is now converted with the documented level
  model sigma = 0.003 * sqrt(value) and reported as converted with the
  model named. The bundled fixture's L lines (which encoded the wrong
  meaning) and the hand-built equivalent in tests/test_starnet.py were
  updated to match; no other existing test changed.
- FIX: .ORDER now also parses the documented point-order tokens
  ATFROMTO / FROMATTO (either may appear alongside NE/EN); ATFROMTO
  reorders A-record stations (at-from-to) instead of the line being
  skipped and its angles parsed with the wrong station order.
- Documented-but-unsupported records PH, SS, TB, T, TE, DV and V are
  now skipped with specific reasons instead of a generic
  "unrecognised record type" note.
- Added tools/gama_diff.py (NetAdjust → GNU Gama XML converter and
  coordinate differ) and tests/test_gama_diff.py (skips cleanly when
  Gama is absent). Agreement on the bundled examples: 0.001 mm max
  (example project, 10 coordinates) and 0.000 mm max (mixed project
  conventional subset, 7 coordinates); pass bar is 1 mm.
- Added tests/test_starnet_vendor.py pinning the vendor-documented
  examples above. Suite: 49 tests.

## [1.1.0] — 2026-12-18
- STAR*NET .dat import (engine/starnet.py): coordinates with fixed/free
  status, distances, angles, direction sets (shared orientation
  unknown per setup), azimuths and quadrant bearings (converted to
  azimuths), height differences, and .UNITS/.ORDER/.ANGLES/.INSTRUMENT
  inline commands (instrument distance precision in const + ppm form is
  expanded to a per-observation sigma). Every non-blank line is
  accounted for in an ImportReport — imported, converted, or skipped
  with its line number; nothing is silently dropped. Records without a
  stated precision use file defaults or documented NetAdjust defaults
  and are flagged as converted.
- GNSS baseline-vector observations (gps_vector): observed ΔE/ΔN/ΔH
  with the full 3×3 covariance per vector, in JSON projects and in an
  optional vectors.csv in CSV bundles (old files load unchanged).
  STAR*NET GPS G/G2 line pairs import onto the same model; a vector
  without covariance data is reported unimportable — no covariance is
  ever invented.
- Engine: block-diagonal weights (each vector contributes the inverse
  of its 2×2 (ΔE,ΔN) marginal covariance) and full-Qvv statistics, so
  redundancy numbers and Baarda w-tests for vector components respect
  their correlations. ΔH is adjusted in the 1D network with
  sigma = sqrt(cov_hh); height/horizontal cross-covariances are stored
  and reported as set aside by the 2D/1D split (a combined 3D
  adjustment remains on the roadmap).
- Reports list one residual row per vector component and a GNSS
  vector count; the app plot draws GNSS baselines in green.
- Bundled mixed example (total-station perimeter + GNSS ties to the
  centre point) in examples/mixed-project.json.
- Validation: 40 tests, including STAR*NET fixture equivalence with a
  hand-built project (1 mm), zero-error vector recovery, diagonal
  covariance equivalence with scalar observations (machine precision),
  correlated Monte Carlo ellipse coverage (200 trials), a vector-only
  datum-defect case, and a planted 5 cm component blunder.

## [0.1.1] — 2026-12-16
- Added `--smoke` mode to the desktop app: builds the window, runs the
  Load example path, and verifies tables, report, and adjusted
  coordinates (within 10 mm of truth), exiting 0/1. No user interaction.
- Added a GitHub Actions workflow (windows-latest) that runs the test
  suite, builds NetAdjust.exe with PyInstaller, smoke-tests the built
  exe, uploads it as a downloadable artifact, and attaches it to the
  release on version tags. The Windows .exe no longer requires a local
  Windows build to produce or verify.
- Added a GUI smoke test to the test suite (skips without a display).

## [0.1.0] — 2026-10-29
- Initial release.
- 2D parametric weighted least-squares network adjustment (Gauss–Newton):
  distances, angles, direction sets with per-setup orientation unknowns,
  azimuths, weighted coordinate observations.
- Separate 1D level-network adjustment: height differences and height observations.
- Full statistics: sigma0, chi-square global test, standardized (Baarda w)
  and studentized residuals, redundancy numbers, covariance, 95% error ellipses.
- Datum-defect detection with actionable error messages.
- JSON and CSV-bundle project files; text/HTML reports; adjusted-coordinate CSV.
- Tkinter desktop app (coordinates, residuals, report, plot) and CLI.
- Worked example network and a validation test suite (closed-form, zero-error,
  Monte-Carlo ellipse-coverage, and blunder-detection tests).
