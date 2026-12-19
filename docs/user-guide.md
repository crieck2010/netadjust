# User guide

## Desktop app

1. Launch `NetAdjust.exe` (or `netadjust-app` from a Python install).
2. **Load example** to see a complete run, or **Open project…** for your
   own JSON project file.
3. **Run adjustment.** Tabs:
   - *Adjusted coordinates* — coordinates, sigmas, 95% error ellipses.
   - *Residuals* — every observation with residual, redundancy, w-test.
     Rows marked **CHECK** are suspected blunders (|w| > 3.29).
   - *Report* — the full text report (the record copy).
   - *Plot* — network sketch from the adjusted coordinates.
4. **Save report… / Save adjusted CSV…** for the job file.

## Reading the result — the three checks that matter

1. **Chi-square PASS/FAIL.** FAIL means your a priori sigmas and your
   residuals disagree. Look for blunders first, then honest sigmas
   (a 5″ gun is not a 1″ gun; a distance sigma should be a + b·ppm, not a
   flat guess for every leg).
2. **Flagged observations.** A CHECK row is a *suspect*, not a verdict.
   Check the field notes; if the observation is genuinely bad, remove or
   re-observe it and re-run. Never delete observations just to make the
   test pass — and watch redundancy: an observation with redundancy near
   zero *cannot* be checked by the adjustment at all.
3. **Sigma0 near 1** and ellipses sized for the job's tolerance. Sigma0 far
   above 1 with no flags usually means uniformly optimistic sigmas.

## CLI

```bash
netadjust adjust network.json --out results/
netadjust adjust network.dat --out results/
netadjust demo --out demo-out/
```

A project with both horizontal and height observations produces both a
2D and a 1D result from the same file.

## STAR*NET files and GNSS vectors (v1.1)

Open a `.dat` file in the app or pass it to the CLI and NetAdjust
imports it, showing an import report that accounts for every line of
the file: imported, converted (a quadrant bearing turned into an
azimuth, a default sigma applied — the report says which), or skipped
with its line number. Nothing is dropped silently. With `--out`, the
CLI also writes the import report and the converted project as JSON.

GNSS baselines enter a project as `gps_vector` observations (JSON,
`vectors.csv`, or STAR*NET `G`/`G2` line pairs). Each vector is
weighted by the inverse of its own covariance — the components are
correlated, and the adjustment treats them that way. In the residual
table a vector appears as three rows (dE, dN in the 2D result, dH in
the 1D result), each with its own redundancy and w-test. In the plot,
GNSS baselines are drawn green and total-station lines blue-grey.

One limitation to know about: NetAdjust adjusts horizontal and height
networks separately, so a vector's height/horizontal cross-covariances
are set aside by that split. The report names every affected vector;
the stored covariance is never altered, and a future combined 3D
adjustment will use it in full. A GPS vector whose file carries no
covariance is refused at import — NetAdjust will not invent one.

The bundled mixed example (`examples/mixed-project.json`) is a
total-station perimeter with GNSS vectors tying the centre point —
a good template for real mixed jobs.

Created 2026-10-29 · updated for NetAdjust v1.1.0, 2026-12-18
