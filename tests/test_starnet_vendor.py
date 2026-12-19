"""Vendor-evidenced STAR*NET importer tests (v1.1.1 verification pass).

Every case here is pinned to documentation actually retrieved from
MicroSurvey's own properties during the verification pass:

- MicroSurvey STAR*NET Import Guide, leveling page "Legacy Manual
  Notes or Spreadsheet" (SN_Importer2_6.htm):
    "E BM1 100.00!" fixes BM1 at elevation 100.00;
    "L 33-34 0.10031 61" — dh 0.10031, 61 = distance between benchmarks;
    "L BM1-BM2 1.4521 3" — dh 1.4521, 3 = number of turns.
  The third L field is a weighting value, not a standard error.
- Import Guide, Carlson converter page (SN_Importer1_22.htm): the
  record-type list (E, C, B, M, SS, TB, T, TE, DV, D, A, V) and
  ".ORDER — Specifies point order (AtFromTo or FromAtTo) in the
  measurement record, and/or the order of NORTH/EAST or EAST/NORTH
  in control records."
- Import Guide, Javad page (SN_Importer4_17.htm): GPS data uses a
  "PH" record for the base position (latitude, longitude, ellipsoid
  height) and "GPS WEIGHT STDERRCORRELATION" as an inline command.

Retrieved pages are archived with the verification report under
~/workspace/least-squares-adjustment/vendor/.
"""

import math

from netadjust.engine.starnet import parse_starnet


def _entries(report, code):
    return [e for e in report.entries if e.raw.strip().upper().startswith(code)]


def test_vendor_elevation_example():
    proj, report = parse_starnet("E BM1 100.00!")
    assert proj.points["BM1"].h == 100.00
    assert proj.points["BM1"].fixed_h is True
    assert report.counts()["skipped"] == 0


def test_vendor_level_weighting_is_distance_or_turns():
    proj, report = parse_starnet(
        "E BM1 100.00!\n"
        "L 33-34 0.10031 61\n"
        "L BM1-BM2 1.4521 3\n")
    obs = {o.frm + "-" + o.to: o for o in proj.observations}
    # sigma = 0.003 * sqrt(weighting value), NOT the raw third field.
    assert math.isclose(obs["33-34"].sigma, 0.003 * math.sqrt(61), rel_tol=1e-9)
    assert math.isclose(obs["BM1-BM2"].sigma, 0.003 * math.sqrt(3), rel_tol=1e-9)
    assert obs["33-34"].value == 0.10031
    assert obs["BM1-BM2"].value == 1.4521
    for e in _entries(report, "L "):
        assert e.status == "converted"
        assert "weighting value" in e.note


def test_level_without_weight_uses_flat_default():
    proj, report = parse_starnet("L A-B 1.000\n")
    assert proj.observations[0].sigma == 0.003


def test_order_atfromto_reorders_angle_stations():
    # .ORDER AtFromTo: the A record's stations are at-from-to.
    proj, report = parse_starnet(
        ".ORDER NE ATFROMTO\n"
        "C A 0 0 !\nC B 100 0 !\nC C 50 100\n"
        "A A-B-C 296-33-54.2 5\n")
    ang = [o for o in proj.observations if o.kind == "angle"]
    assert len(ang) == 1
    assert (ang[0].at, ang[0].frm, ang[0].to) == ("A", "B", "C")
    assert "AtFromTo" in _entries(report, "A ")[0].note


def test_order_fromatto_is_default_behaviour():
    proj, _report = parse_starnet(
        "C A 0 0 !\nC B 100 0 !\nC C 50 100\n"
        "A B-A-C 296-33-54.2 5\n")
    ang = [o for o in proj.observations if o.kind == "angle"][0]
    assert (ang.at, ang.frm, ang.to) == ("A", "B", "C")


def test_known_unsupported_records_flagged_specifically():
    text = "\n".join([
        "PH BASE 45-00-00.0 -70-00-00.0 12.3",
        "SS A-X 10.0 45-00-00.0",
        "TB A",
        "T A-B 10.0",
        "TE B",
        "DV A-B 100.0 89-00-00.0",
        "V A-B 89-00-00.0",
    ])
    _proj, report = parse_starnet(text)
    assert report.counts()["skipped"] == 7
    for e in report.entries:
        assert e.status == "skipped"
        assert "unrecognised" not in e.note  # specific reason, not generic
    notes = " ".join(e.note for e in report.entries)
    assert "geodetic" in notes and "sideshot" in notes
    assert "traverse" in notes and "3D" in notes


def test_gps_inline_command_is_project_setting():
    _proj, report = parse_starnet(".GPS WEIGHT STDERRCORRELATION 1.0\n")
    e = report.entries[0]
    assert e.status == "skipped"
    assert "project setting" in e.note
