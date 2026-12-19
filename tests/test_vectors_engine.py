"""GNSS vector engine tests (v1.1 M3): validation V1-V5 from the spec."""

import math

import numpy as np
import pytest

from netadjust.engine import (
    CoordinateObs,
    GpsVectorObs,
    HeightObs,
    Point,
    Project,
    adjust_level_network,
    adjust_network_2d,
)
from netadjust.engine.adjust2d import DatumDefectError
from netadjust.engine.report import render_text

TRUTH = {
    "A": (0.0, 0.0, 100.0),
    "B": (200.0, 0.0, 101.0),
    "C": (200.0, 150.0, 102.0),
    "D": (0.0, 150.0, 100.5),
    "E": (100.0, 80.0, 101.2),
}
PAIRS = [("A", "B"), ("B", "C"), ("C", "D"), ("D", "A"), ("A", "C"),
         ("B", "D"), ("A", "E"), ("B", "E"), ("C", "E"), ("D", "E")]
# (ee, en, eh, nn, nh, hh): 1 cm horizontal, 2 cm height, correlated.
COV = (1.0e-4, 3.0e-5, 1.0e-5, 1.0e-4, -5.0e-6, 4.0e-4)
COV_DIAG = (1.0e-4, 0.0, 0.0, 1.0e-4, 0.0, 4.0e-4)


def _vector_project(cov=COV, pert=None, approx_offset=0.05, fixed=("A", "B")):
    proj = Project(name="vec-net")
    for pid, (e, n, h) in TRUTH.items():
        fx = pid in fixed
        proj.points[pid] = Point(
            pid, e + (0 if fx else approx_offset), n - (0 if fx else approx_offset),
            h=h, fixed_e=fx, fixed_n=fx, fixed_h=(pid == "A"))
    for i, (f, t) in enumerate(PAIRS):
        de = TRUTH[t][0] - TRUTH[f][0]
        dn = TRUTH[t][1] - TRUTH[f][1]
        dh = TRUTH[t][2] - TRUTH[f][2]
        if pert:
            de, dn, dh = de + pert[i][0], dn + pert[i][1], dh + pert[i][2]
        proj.observations.append(GpsVectorObs(f, t, de, dn, dh, cov))
    return proj


def test_v1_zero_error_recovers_truth():
    proj = _vector_project()
    res = adjust_network_2d(proj)
    assert res.converged
    for pid, (e, n, _h) in TRUTH.items():
        assert res.adjusted[pid]["e"] == pytest.approx(e, abs=1e-6)
        assert res.adjusted[pid]["n"] == pytest.approx(n, abs=1e-6)
    assert res.vtpv == pytest.approx(0.0, abs=1e-12)
    hres = adjust_level_network(proj)
    for pid, (_e, _n, h) in TRUTH.items():
        assert hres.adjusted[pid]["h"] == pytest.approx(h, abs=1e-9)
    # One residual row per component: 2 per vector in 2D, 1 in 1D.
    assert len(res.observations) == 2 * len(PAIRS)
    assert len(hres.observations) == len(PAIRS)
    assert {o.label.rsplit(" ", 1)[-1] for o in res.observations} == {"dE", "dN"}
    assert all(o.label.endswith("dH") for o in hres.observations)


def test_v3a_diagonal_covariance_matches_scalar_coordinate_obs():
    # Star of vectors out of the fixed point A: with diagonal covariance
    # each vector is exactly two coordinate observations (+ a height obs).
    vec_proj = Project(name="star-vec")
    vec_proj.points["A"] = Point("A", 0.0, 0.0, h=100.0,
                                 fixed_e=True, fixed_n=True, fixed_h=True)
    scalar_proj = Project(name="star-scalar")
    scalar_proj.points["A"] = Point("A", 0.0, 0.0, h=100.0,
                                    fixed_e=True, fixed_n=True, fixed_h=True)
    rng = np.random.default_rng(7)
    for pid in ("B", "C", "D", "E"):
        e, n, h = TRUTH[pid]
        vec_proj.points[pid] = Point(pid, e + 0.04, n - 0.03, h=h + 0.01)
        scalar_proj.points[pid] = Point(pid, e + 0.04, n - 0.03, h=h + 0.01)
        de, dn, dh = e - 0.0 + rng.normal(0, 0.008), n - 0.0 + rng.normal(0, 0.008), h - 100.0
        vec_proj.observations.append(GpsVectorObs("A", pid, de, dn, dh, COV_DIAG))
        scalar_proj.observations.append(
            CoordinateObs(pid, "e", de, sigma=math.sqrt(COV_DIAG[0])))
        scalar_proj.observations.append(
            CoordinateObs(pid, "n", dn, sigma=math.sqrt(COV_DIAG[3])))
        scalar_proj.observations.append(HeightObs(pid, 100.0 + dh, sigma=math.sqrt(COV_DIAG[5])))
    rv = adjust_network_2d(vec_proj)
    rs = adjust_network_2d(scalar_proj)
    for pid in ("B", "C", "D", "E"):
        assert rv.adjusted[pid]["e"] == pytest.approx(rs.adjusted[pid]["e"], abs=1e-9)
        assert rv.adjusted[pid]["n"] == pytest.approx(rs.adjusted[pid]["n"], abs=1e-9)
    hv = adjust_level_network(vec_proj)
    hs = adjust_level_network(scalar_proj)
    for pid in ("B", "C", "D", "E"):
        assert hv.adjusted[pid]["h"] == pytest.approx(hs.adjusted[pid]["h"], abs=1e-9)


def test_v3b_correlated_vectors_match_brute_force_wls():
    proj = _vector_project(pert=[(0.004 * (i % 3 - 1), 0.003 * (i % 2), 0.0)
                                 for i in range(len(PAIRS))])
    res = adjust_network_2d(proj)
    # Independent brute-force linear WLS over the free coordinates.
    free = [pid for pid in TRUTH if pid not in ("A", "B")]
    idx = {}
    for pid in free:
        idx[(pid, "e")] = len(idx)
        idx[(pid, "n")] = len(idx)
    rows, lvec, blocks = [], [], []
    for o in proj.obs_vectors():
        base = len(rows)
        for axis, comp in ((0, o.d_e), (1, o.d_n)):
            row = np.zeros(len(idx))
            key_t = (o.to, "e" if axis == 0 else "n")
            key_f = (o.frm, "e" if axis == 0 else "n")
            if key_t in idx:
                row[idx[key_t]] += 1.0
            if key_f in idx:
                row[idx[key_f]] -= 1.0
            pred0 = proj.points[o.to].e if axis == 0 else proj.points[o.to].n
            pred0 -= proj.points[o.frm].e if axis == 0 else proj.points[o.frm].n
            rows.append(row)
            lvec.append(comp - pred0)
        blocks.append((base, np.array([[o.cov[0], o.cov[1]], [o.cov[1], o.cov[3]]])))
    A = np.array(rows)
    lvec = np.array(lvec)
    P = np.zeros((len(rows), len(rows)))
    for base, c2 in blocks:
        P[base:base + 2, base:base + 2] = np.linalg.inv(c2)
    dx = np.linalg.solve(A.T @ P @ A, A.T @ P @ lvec)
    for pid in free:
        e0 = proj.points[pid].e
        n0 = proj.points[pid].n
        assert res.adjusted[pid]["e"] == pytest.approx(e0 + dx[idx[(pid, "e")]], abs=1e-7)
        assert res.adjusted[pid]["n"] == pytest.approx(n0 + dx[idx[(pid, "n")]], abs=1e-7)
    # Redundancy numbers (full Qvv path) still sum to the dof.
    assert sum(o.redundancy for o in res.observations) == pytest.approx(res.dof, abs=1e-6)


def test_v4_vector_only_network_without_datum_raises():
    proj = _vector_project(fixed=())
    with pytest.raises(DatumDefectError):
        adjust_network_2d(proj)


def test_v5_blunder_in_one_component_is_flagged():
    pert = [(0.0, 0.0, 0.0)] * len(PAIRS)
    i = PAIRS.index(("C", "E"))
    pert[i] = (0.05, 0.0, 0.0)  # +5 cm on dE of C-E
    proj = _vector_project(pert=pert)
    res = adjust_network_2d(proj)
    worst = max(res.observations, key=lambda r: abs(r.w_test))
    assert worst.label == "gps C-E dE"
    assert worst.flagged


def test_v2_monte_carlo_correlated_coverage():
    rng = np.random.default_rng(20261218)
    cov3 = np.array([[COV[0], COV[1], COV[2]],
                     [COV[1], COV[3], COV[4]],
                     [COV[2], COV[4], COV[5]]])
    chol = np.linalg.cholesky(cov3)
    trials, inside = 200, 0
    for _ in range(trials):
        pert = [tuple(chol @ rng.standard_normal(3)) for _ in PAIRS]
        proj = _vector_project(pert=pert, approx_offset=0.0)
        res = adjust_network_2d(proj)
        a, b, theta = res.ellipses["E"]
        de = res.adjusted["E"]["e"] - TRUTH["E"][0]
        dn = res.adjusted["E"]["n"] - TRUTH["E"][1]
        x = de * math.sin(theta) + dn * math.cos(theta)
        y = de * math.cos(theta) - dn * math.sin(theta)
        if (x / a) ** 2 + (y / b) ** 2 <= 1.0:
            inside += 1
    coverage = inside / trials
    assert 0.85 <= coverage <= 1.0, f"95% ellipse coverage was {coverage:.2f}"


def test_report_notes_vectors_and_set_aside_covariances():
    proj = _vector_project()
    res = adjust_network_2d(proj)
    text = render_text(res, proj)
    assert "GNSS vectors: 10" in text
    assert any("set aside by the 2D/1D split" in w for w in res.warnings)
    hres = adjust_level_network(proj)
    assert any("set aside by the 2D/1D split" in w for w in hres.warnings)
