"""STAR*NET .dat import tests (v1.1 M1) and the V6 cross-check."""

import math
from pathlib import Path

import pytest

from netadjust.engine import (
    AngleObs,
    AzimuthObs,
    DirectionObs,
    DistanceObs,
    HeightDiffObs,
    Point,
    Project,
    adjust_level_network,
    adjust_network_2d,
)
from netadjust.engine.angles import RAD_PER_ARCSEC, parse_angle
from netadjust.engine.io import load_project
from netadjust.engine.starnet import load_starnet, parse_starnet

FIXTURE = Path(__file__).parent / "fixtures" / "sample_network.dat"


def test_fixture_imports_all_record_families():
    proj, report = load_starnet(FIXTURE)
    kinds = [o.kind for o in proj.observations]
    assert kinds.count("distance") == 10
    assert kinds.count("angle") == 8
    assert kinds.count("azimuth") == 1
    assert kinds.count("direction") == 3
    assert kinds.count("height_diff") == 6
    assert proj.units == "m"
    # Fixed markers honoured.
    assert proj.points["A"].fixed_en and proj.points["B"].fixed_en
    assert proj.points["A"].fixed_h
    assert not proj.points["C"].fixed_en
    # .ORDER NE: C line for E was "C E 1097.000 1103.000" -> N=1097, E=1103.
    assert proj.points["E"].e == pytest.approx(1103.0)
    assert proj.points["E"].n == pytest.approx(1097.0)
    # Direction set shares one setup.
    dirs = [o for o in proj.observations if isinstance(o, DirectionObs)]
    assert len({o.setup for o in dirs}) == 1
    # .INSTRUMENT defaults expanded: sigma = 0.002 + 2 ppm * dist.
    d0 = next(o for o in proj.observations if isinstance(o, DistanceObs))
    assert d0.sigma == pytest.approx(0.002 + 2e-6 * d0.value)
    a0 = next(o for o in proj.observations if isinstance(o, AngleObs))
    assert a0.sigma == pytest.approx(5.0 * RAD_PER_ARCSEC)


def test_report_accounts_for_every_nonblank_line():
    _proj, report = load_starnet(FIXTURE)
    nonblank = sum(1 for ln in FIXTURE.read_text().splitlines() if ln.strip())
    assert len(report.entries) == nonblank
    skipped = {(e.line_no, e.note) for e in report.skipped}
    # The .PLOT command and the Q junk line must be listed as skipped.
    assert any(".PLOT" in raw for _ln, raw in
               [(e.line_no, e.raw) for e in report.skipped])
    assert any("unrecognised record type" in note for _ln, note in skipped)


def test_quadrant_bearing_converted_to_azimuth():
    text = "C A 0 0 !\nC B 100 100\nB A-B N45-00-00E 3\n"
    proj, report = parse_starnet(text)
    obs = next(o for o in proj.observations if isinstance(o, AzimuthObs))
    assert obs.value == pytest.approx(math.radians(45.0))
    entry = next(e for e in report.entries if e.raw.startswith("B "))
    assert entry.status == "converted"
    assert "quadrant" in entry.note
    # South-west quadrant: S45-00-00W -> azimuth 225 deg.
    proj2, _ = parse_starnet("C A 0 0 !\nC B 100 100\nB A-B S45-00-00W\n")
    obs2 = next(o for o in proj2.observations if isinstance(o, AzimuthObs))
    assert obs2.value == pytest.approx(math.radians(225.0))


def test_missing_precision_uses_documented_default_and_flags():
    text = "C A 0 0 !\nC B 100 0\nD A-B 100.0\n"
    proj, report = parse_starnet(text)
    obs = next(o for o in proj.observations if isinstance(o, DistanceObs))
    assert obs.sigma == pytest.approx(0.005)  # documented NetAdjust default
    entry = next(e for e in report.entries if e.raw.startswith("D "))
    assert entry.status == "converted"
    assert "NetAdjust default" in entry.note


def test_units_feet_and_order_en():
    text = ".UNITS FEET\n.ORDER EN\nC A 0 0 !\nC B 300 400\nD A-B 500.0 0.01\n"
    proj, _report = parse_starnet(text)
    assert proj.units == "ft"
    # .ORDER EN: C line for B is E=300, N=400.
    assert proj.points["B"].e == pytest.approx(300.0)
    assert proj.points["B"].n == pytest.approx(400.0)


def test_dat_loads_through_main_loader(tmp_path):
    target = tmp_path / "net.dat"
    target.write_text(FIXTURE.read_text())
    proj = load_project(target)
    assert len(proj.points) == 5
    assert any(o.kind == "direction" for o in proj.observations)


def _hand_built_equivalent() -> Project:
    """The fixture network built by hand with identical values/sigmas."""
    proj = Project(name="hand", units="m")
    coords = {  # pid: (e, n, h, fixed)
        "A": (1000.0, 1000.0, 100.0, True),
        "B": (1200.0, 1000.0, 101.25, True),
        "C": (1200.0, 1200.0, 102.1, False),
        "D": (1000.0, 1200.0, 100.85, False),
        "E": (1103.0, 1097.0, 101.5, False),
    }
    for pid, (e, n, h, fx) in coords.items():
        proj.points[pid] = Point(pid, e, n, h=h, fixed_e=fx, fixed_n=fx,
                                 fixed_h=(pid == "A"))
    dists = [("A", "B", 200.006), ("B", "C", 199.993), ("C", "D", 200.003),
             ("D", "A", 200.008), ("A", "C", 282.837), ("B", "D", 282.850),
             ("A", "E", 141.481), ("B", "E", 137.181), ("C", "E", 141.477),
             ("D", "E", 145.670)]
    for f, t, d in dists:
        proj.observations.append(
            DistanceObs(f, t, d, sigma=0.002 + 2e-6 * d))
    angles = [("D", "A", "B", "90-00-05.0"), ("A", "B", "C", "89-59-56.0"),
              ("B", "C", "D", "90-00-06.0"), ("C", "D", "A", "89-59-55.0"),
              ("E", "A", "B", "43-16-57.9"), ("E", "B", "C", "44-59-54.0"),
              ("E", "C", "D", "46-43-09.1"), ("E", "D", "A", "44-59-58.0")]
    for bs, at, fs, v in angles:
        proj.observations.append(
            AngleObs(at, bs, fs, parse_angle(v), sigma=5.0 * RAD_PER_ARCSEC))
    proj.observations.append(
        AzimuthObs("A", "B", parse_angle("90-00-02.0"), sigma=3.0 * RAD_PER_ARCSEC))
    for to, v in (("A", "0-00-00.0"), ("C", "270-00-00.0"), ("B", "315-00-00.0")):
        proj.observations.append(
            DirectionObs("D", to, parse_angle(v), sigma=5.0 * RAD_PER_ARCSEC,
                         setup="SN-D-1"))
    # Level sigmas follow the vendor weighting model verified in the
    # v1.1.1 verification pass: the fixture's third field is the run
    # distance, and sigma = 0.003 * sqrt(distance).
    dh = [("A", "B", 1.252, 200), ("B", "C", 0.847, 200),
          ("C", "D", -1.249, 200), ("D", "A", -0.852, 200),
          ("A", "E", 1.503, 141), ("E", "C", 0.599, 141)]
    for f, t, v, w in dh:
        proj.observations.append(
            HeightDiffObs(f, t, v, sigma=0.003 * w ** 0.5))
    return proj


def test_v6_imported_matches_hand_built():
    imported, _report = load_starnet(FIXTURE)
    hand = _hand_built_equivalent()
    r_imp = adjust_network_2d(imported)
    r_hand = adjust_network_2d(hand)
    for pid in hand.points:
        assert r_imp.adjusted[pid]["e"] == pytest.approx(r_hand.adjusted[pid]["e"], abs=1e-3)
        assert r_imp.adjusted[pid]["n"] == pytest.approx(r_hand.adjusted[pid]["n"], abs=1e-3)
    h_imp = adjust_level_network(imported)
    h_hand = adjust_level_network(hand)
    for pid in hand.points:
        assert h_imp.adjusted[pid]["h"] == pytest.approx(h_hand.adjusted[pid]["h"], abs=1e-3)
