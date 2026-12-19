"""STAR*NET GPS vector import (v1.1 M4) and the mixed example network."""

from pathlib import Path

import pytest

from netadjust.engine import adjust_level_network, adjust_network_2d
from netadjust.engine.example import TRUE
from netadjust.engine.io import load_project
from netadjust.engine.mixed_example import mixed_example_project
from netadjust.engine.starnet import parse_starnet

GPS_TEXT = """\
C A 1000.000 1000.000 100.000 !
C B 1000.000 1200.000 !
E B 101.250
G A-B 200.006 -0.004 1.252
G2 0.000064 0.000016 0.000008 0.000064 -0.000006 0.000225
D A-B 200.003 0.004
"""


def test_gps_pair_imports_with_covariance():
    proj, report = parse_starnet(GPS_TEXT)
    vecs = proj.obs_vectors()
    assert len(vecs) == 1
    v = vecs[0]
    assert (v.frm, v.to) == ("A", "B")
    assert v.d_e == pytest.approx(200.006)
    assert v.d_h == pytest.approx(1.252)
    assert v.cov == pytest.approx(
        (0.000064, 0.000016, 0.000008, 0.000064, -0.000006, 0.000225))
    # Every non-blank line is accounted for exactly once.
    nonblank = sum(1 for ln in GPS_TEXT.splitlines() if ln.strip())
    assert len(report.entries) == nonblank
    g_entry = next(e for e in report.entries if e.raw.startswith("G "))
    assert g_entry.status == "imported"


def test_gps_without_covariance_is_unimportable_not_invented():
    text = "C A 1000 1000 !\nC B 1000 1200\nG A-B 200.0 0.0 1.25\nD A-B 200.0 0.004\n"
    proj, report = parse_starnet(text)
    assert proj.obs_vectors() == []
    g_entry = next(e for e in report.entries if e.raw.startswith("G "))
    assert g_entry.status == "skipped"
    assert "unimportable" in g_entry.note


def test_g2_without_g_is_skipped():
    text = "C A 1000 1000 !\nG2 0.0001 0 0 0.0001 0 0.0004\n"
    proj, report = parse_starnet(text)
    assert proj.obs_vectors() == []
    entry = next(e for e in report.entries if e.raw.startswith("G2"))
    assert entry.status == "skipped"


def test_mixed_file_adjusts():
    proj, _report = parse_starnet(GPS_TEXT)
    res = adjust_network_2d(proj)
    assert res.adjusted["B"]["e"] == pytest.approx(1200.0, abs=0.01)
    hres = adjust_level_network(proj)
    assert hres.adjusted["B"]["h"] == pytest.approx(101.25, abs=0.01)
    assert any(o.label == "gps A-B dH" for o in hres.observations)


def test_mixed_example_network():
    proj = mixed_example_project()
    res = adjust_network_2d(proj)
    assert res.converged and res.dof > 0
    for pid, (e, n, _h) in TRUE.items():
        assert res.adjusted[pid]["e"] == pytest.approx(e, abs=0.01)
        assert res.adjusted[pid]["n"] == pytest.approx(n, abs=0.01)
    hres = adjust_level_network(proj)
    for pid, (_e, _n, h) in TRUE.items():
        assert hres.adjusted[pid]["h"] == pytest.approx(h, abs=0.01)
    # The shipped JSON copy loads and adjusts identically.
    shipped = load_project(Path(__file__).parent.parent / "examples" / "mixed-project.json")
    res2 = adjust_network_2d(shipped)
    for pid in TRUE:
        assert res2.adjusted[pid]["e"] == pytest.approx(res.adjusted[pid]["e"], abs=1e-9)
