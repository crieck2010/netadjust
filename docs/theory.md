# Theory — what NetAdjust solves

## Model

Parametric least squares. Each observation *lᵢ* with a priori standard
deviation *σᵢ* is a known nonlinear function of the unknown parameters
(point coordinates, plus one orientation unknown per direction setup):

    lᵢ + vᵢ = fᵢ(x)

Linearizing about approximations x₀ gives **A dx ≈ w**, with
w = l − f(x₀), weights **P = diag(1/σᵢ²)**, and the weighted solution

    dx = (Aᵀ P A)⁻¹ Aᵀ P w

The 2D adjuster iterates (Gauss–Newton) until the largest coordinate
correction is below 1e-7 project units. The 1D problem is linear and is
solved in one step.

Observation equations and their partials:

- **Distance** i→j: f = √(ΔE² + ΔN²); partials ±ΔE/f, ±ΔN/f.
- **Azimuth** i→j: f = atan2(ΔE, ΔN); ∂az/∂Eⱼ = ΔN/L², ∂az/∂Nⱼ = −ΔE/L²,
  origin partials negated.
- **Angle** at a, from b to c: f = (az(a→c) − az(a→b)) mod 360°.
- **Direction** at a to b, setup s: f = az(a→b) − zₛ, where zₛ is the
  setup's orientation unknown (∂f/∂zₛ = −1), initialized by the circular
  mean of (azimuth − direction).
- **Coordinate observation**: f = the coordinate itself (a weighted prior).
- **Height difference**: f = hⱼ − hᵢ. **Height observation**: f = hᵢ.

## GNSS vectors and block weighting (v1.1)

A GNSS baseline observes the coordinate differences (ΔE, ΔN, ΔH)
between two points. Its components are correlated, so a vector cannot
honestly be weighted as three independent scalars. NetAdjust assembles
the weight matrix **P** in blocks: every scalar observation contributes
a 1×1 block 1/σ², and every vector contributes the dense block
**P**ᵥ = **C**ᵥ⁻¹, the inverse of the (ΔE, ΔN) marginal covariance.
All downstream statistics then use the full matrices: vᵀ**P**v, and the
residual cofactor **Qvv = P⁻¹ − A Qxx Aᵀ**, with redundancy numbers
rᵢ = (**Qvv P**)ᵢᵢ. With a diagonal vector covariance the block path
reduces exactly to independent component observations (a regression
test pins this to machine precision).

Because the 2D and 1D adjustments are separate, a vector is split:
(ΔE, ΔN) with its 2×2 marginal covariance goes to the 2D adjustment,
and ΔH with σ = √C_HH goes to the 1D adjustment. The cross-covariances
C_EH and C_NH are not used by either — they are preserved in the stored
observation and listed in the report. This is the one place v1.1 is
not a full 3D treatment; a combined adjustment removes the split.

## Statistics

At the solution, with residuals **v = l − f(x̂)** and cofactor
**Qxx = (Aᵀ P A)⁻¹**:

- **vᵀPv** and **sigma0² = vᵀPv / r**, r = n − u (degrees of freedom).
- **Global test**: vᵀPv is compared with the χ² distribution on r degrees
  of freedom (two-sided 95%). Failure means the residuals are inconsistent
  with the a priori sigmas — blunders, optimistic sigmas, or a datum issue.
  (Failing on the *low* side means sigmas were pessimistic or residuals are
  suspiciously small.)
- **Residual cofactor** Qvv = P⁻¹ − A Qxx Aᵀ. **Redundancy numbers**
  rᵢ = Qvv,ᵢᵢ · Pᵢᵢ sum to r — used as an internal consistency check in tests.
- **Baarda w-test** (data snooping): wᵢ = vᵢ / √Qvv,ᵢᵢ is standard normal
  under the null; |wᵢ| > 3.29 (α ≈ 0.001) flags a suspected blunder.
- **Covariance** of adjusted coordinates: Cx = sigma0² · Qxx.
- **Error ellipses**: from each point's 2×2 block of Cx; semi-axes are
  √(eigenvalue · χ²₂,conf). Studentized residuals divide vᵢ by
  sigma0·√Qvv,ᵢᵢ instead of the a priori √Qvv,ᵢᵢ.

## Datum

Distances, angles and directions determine a network up to translation,
rotation and (for angle/direction-only nets) scale. Without constraints the
normal matrix is singular; NetAdjust detects this and raises
`DatumDefectError` explaining the fix rather than returning coordinates
from a pseudo-inverse that hides the defect.

Created 2026-10-29 · accompanies NetAdjust v0.1.0
