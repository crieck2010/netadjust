#!/usr/bin/env python3
"""Differential test: NetAdjust vs GNU Gama (independent adjustment engine).

Converts a NetAdjust JSON project to GNU Gama's gama-local XML input,
runs gama-local, and diffs the adjusted coordinates against NetAdjust's
own adjustment of the same project. This is the independent-engine
cross-check (verification V6): the two engines share no code.

Conventions (pinned empirically against Gama 2.33 with a known-truth
calibration network; see the verification report):
  - Gama network: axes-xy="en" (x = East, y = North), angles="left-handed"
    (clockwise), so NetAdjust azimuths and clockwise angles carry over
    unchanged apart from units.
  - Gama angular values are in gons, angular stdevs in centicentigons
    (1 arcsec = 1/0.324 cc); distances in metres, distance/dh stdevs
    in millimetres.
  - Gama parameters: sigma-apr=1, sigma-act="apriori" (a priori weights,
    as NetAdjust uses), tol-abs set very large so Gama's gross-error
    rejection does not drop observations NetAdjust would keep.

Scope: distances, angles, directions, azimuths and height differences
are converted. GPS vectors are NOT converted: Gama would solve them in
one combined 3D adjustment with the full covariance, while NetAdjust
v1.1 deliberately splits 2D/1D and sets the height cross-correlations
aside (spec Decision D1), so a vector diff would conflate that
documented modelling difference with engine error. Coordinate
observations are not converted either (the bundled examples use hard
fixed points instead). Both exclusions are reported, never silent.

Usage:
    python tools/gama_diff.py examples/example-project.json
    python tools/gama_diff.py examples/mixed-project.json --gama /path/gama-local

Exit code: 0 if Gama is absent (SKIP) or max coordinate difference
< 1 mm (PASS); 1 if the difference is >= 1 mm (FAIL).
"""

from __future__ import annotations

import argparse
import math
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from netadjust.engine.adjust1d import adjust_level_network  # noqa: E402
from netadjust.engine.adjust2d import adjust_network_2d  # noqa: E402
from netadjust.engine.angles import ARCSEC_PER_RAD  # noqa: E402
from netadjust.engine.io import load_project  # noqa: E402
from netadjust.engine.models import Project  # noqa: E402

GAMA_NS = "{http://www.gnu.org/software/gama/gama-local-adjustment}"
CC_PER_ARCSEC = 1.0 / 0.324
GON_PER_DEG = 10.0 / 9.0


def _gon(rad: float) -> float:
    return math.degrees(rad) * GON_PER_DEG % 400.0


def _cc(rad: float) -> float:
    return rad * ARCSEC_PER_RAD * CC_PER_ARCSEC


def project_to_gama_xml(project: Project) -> tuple[str, list[str]]:
    """Return (xml_text, notes). Raises ValueError on unconvertible input."""
    notes: list[str] = []
    pts: list[str] = []
    for p in project.points.values():
        fix = ""
        adj = ""
        if p.fixed_e and p.fixed_n:
            fix += "xy"
        else:
            adj += "xy"
        if p.h is not None:
            if p.fixed_h:
                fix += "z"
            else:
                adj += "z"
        attrs = f'id="{p.id}" x="{p.e:.4f}" y="{p.n:.4f}"'
        if p.h is not None:
            attrs += f' z="{p.h:.4f}"'
        if fix:
            attrs += f' fix="{fix}"'
        if adj:
            attrs += f' adj="{adj}"'
        pts.append(f"<point {attrs} />")

    obs_blocks: list[str] = []
    standalone: list[str] = []
    dir_groups: dict[tuple[str, str], list] = {}
    n_vectors = 0
    for o in project.observations:
        if o.kind == "distance":
            standalone.append(
                f'<obs from="{o.frm}"><distance to="{o.to}" '
                f'val="{o.value:.5f}" stdev="{o.sigma * 1000.0:.3f}" /></obs>')
        elif o.kind == "angle":
            standalone.append(
                f'<obs from="{o.at}"><angle bs="{o.frm}" fs="{o.to}" '
                f'val="{_gon(o.value):.7f}" stdev="{_cc(o.sigma):.3f}" /></obs>')
        elif o.kind == "azimuth":
            standalone.append(
                f'<obs from="{o.frm}"><azimuth to="{o.to}" '
                f'val="{_gon(o.value):.7f}" stdev="{_cc(o.sigma):.3f}" /></obs>')
        elif o.kind == "direction":
            dir_groups.setdefault((o.at, o.setup), []).append(o)
        elif o.kind == "height_diff":
            standalone.append(
                f'<height-differences><dh from="{o.frm}" to="{o.to}" '
                f'val="{o.value:.5f}" stdev="{o.sigma * 1000.0:.3f}" />'
                f'</height-differences>')
        elif o.kind == "gps_vector":
            n_vectors += 1
        elif o.kind in ("coordinate", "height"):
            raise ValueError(
                f"observation kind {o.kind!r} is not converted by gama_diff "
                "(use fixed points / height differences instead)")
        else:
            raise ValueError(f"unknown observation kind {o.kind!r}")
    for (at, _setup), dirs in dir_groups.items():
        inner = "".join(
            f'<direction to="{o.to}" val="{_gon(o.value):.7f}" '
            f'stdev="{_cc(o.sigma):.3f}" />' for o in dirs)
        obs_blocks.append(f'<obs from="{at}">{inner}</obs>')
    if n_vectors:
        notes.append(
            f"{n_vectors} GPS vector(s) excluded from the Gama comparison "
            "(combined-3D vs split-2D/1D modelling difference, spec D1); "
            "conventional observations only were compared")

    body = "\n".join(pts + obs_blocks + standalone)
    xml = (
        '<?xml version="1.0" ?>\n'
        '<gama-local xmlns="http://www.gnu.org/software/gama/gama-local">\n'
        '<network axes-xy="en" angles="left-handed">\n'
        f"<description>NetAdjust differential test: {project.name}</description>\n"
        '<parameters sigma-apr="1" sigma-act="apriori" conf-pr="0.95" '
        'tol-abs="10000000" />\n'
        f"<points-observations>\n{body}\n</points-observations>\n"
        "</network>\n</gama-local>\n"
    )
    return xml, notes


def run_gama(gama_bin: str, xml_text: str, workdir: Path) -> dict[str, dict[str, float]]:
    inp = workdir / "input.xml"
    outp = workdir / "output.xml"
    inp.write_text(xml_text, encoding="utf-8")
    proc = subprocess.run(
        [gama_bin, "--xml", str(outp), str(inp)],
        capture_output=True, text=True, timeout=120)
    if not outp.exists():
        raise RuntimeError(f"gama-local produced no output: {proc.stdout} {proc.stderr}")
    root = ET.parse(outp).getroot()
    err = root.find(f"{GAMA_NS}error")
    if err is not None:
        desc = "; ".join(d.text or "" for d in err.iter(f"{GAMA_NS}description"))
        raise RuntimeError(f"gama-local error: {desc}")
    adjusted: dict[str, dict[str, float]] = {}
    for coords in root.iter(f"{GAMA_NS}coordinates"):
        adj_section = coords.find(f"{GAMA_NS}adjusted")
        if adj_section is None:
            continue
        for pt in adj_section.iter(f"{GAMA_NS}point"):
            pid = pt.findtext(f"{GAMA_NS}id")
            entry = {}
            for axis in ("x", "y", "z"):
                v = pt.findtext(f"{GAMA_NS}{axis}")
                if v is not None:
                    entry[axis] = float(v)
            if entry:
                adjusted[pid] = entry
    return adjusted


def conventional_subset(project: Project) -> Project:
    """The project with GPS vectors removed (the Gama-compared subset).

    Points left unreferenced by any remaining observation (e.g. a point
    connected only by GPS vectors) are dropped as well: neither engine
    can adjust them from the conventional subset alone.
    """
    sub = Project(name=project.name, units=project.units)
    sub.observations = [o for o in project.observations if o.kind != "gps_vector"]
    referenced: set[str] = set()
    for o in sub.observations:
        for v in vars(o).values():
            if isinstance(v, str) and v in project.points:
                referenced.add(v)
    sub.points = {
        pid: p for pid, p in project.points.items()
        if pid in referenced or (p.fixed_e and p.fixed_n) or p.fixed_h
    }
    return sub


def compare(project: Project, gama_adj: dict) -> list[tuple[str, str, float]]:
    """Return [(point, axis, diff_metres)] for every compared coordinate."""
    diffs: list[tuple[str, str, float]] = []
    if project.obs_2d():
        res2 = adjust_network_2d(project)
        for pid, adj in res2.adjusted.items():
            g = gama_adj.get(pid, {})
            if "x" in g:
                diffs.append((pid, "E", abs(g["x"] - adj["e"])))
            if "y" in g:
                diffs.append((pid, "N", abs(g["y"] - adj["n"])))
    if project.obs_1d():
        res1 = adjust_level_network(project)
        for pid, adj in res1.adjusted.items():
            g = gama_adj.get(pid, {})
            if "z" in g:
                diffs.append((pid, "H", abs(g["z"] - adj["h"])))
    return diffs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("project", help="NetAdjust JSON project file")
    ap.add_argument("--gama", default=None,
                    help="path to gama-local (default: search PATH)")
    ap.add_argument("--keep", action="store_true",
                    help="keep the temporary Gama input/output files")
    args = ap.parse_args(argv)

    gama_bin = args.gama or shutil.which("gama-local") or shutil.which("gama")
    if not gama_bin:
        print("SKIP: gama-local (GNU Gama) not found on PATH; "
              "differential test not run.")
        return 0

    project = load_project(args.project)
    xml_text, notes = project_to_gama_xml(project)
    for n in notes:
        print(f"note: {n}")
    workdir = Path(tempfile.mkdtemp(prefix="gama-diff-"))
    try:
        gama_adj = run_gama(gama_bin, xml_text, workdir)
        if args.keep:
            print(f"Gama files kept in {workdir}")
    finally:
        if not args.keep:
            shutil.rmtree(workdir, ignore_errors=True)
    # Like-for-like: NetAdjust adjusts the same observation subset Gama
    # received. (Diffing Gama-conventional against NetAdjust-with-vectors
    # would measure the vectors' influence on the network, not engine
    # agreement; that influence is reported separately below.)
    subset = conventional_subset(project)
    diffs = compare(subset, gama_adj)
    if not diffs:
        print("FAIL: no coordinates were compared")
        return 1
    if len(subset.observations) != len(project.observations):
        # Informational: how much the excluded observations move the
        # NetAdjust solution itself (network influence, not engine error).
        moves: list[float] = []
        if subset.obs_2d() and project.obs_2d():
            a = adjust_network_2d(project).adjusted
            b = adjust_network_2d(subset).adjusted
            for pid in b:
                moves.append(abs(a[pid]["e"] - b[pid]["e"]))
                moves.append(abs(a[pid]["n"] - b[pid]["n"]))
        if subset.obs_1d() and project.obs_1d():
            a = adjust_level_network(project).adjusted
            b = adjust_level_network(subset).adjusted
            for pid in b:
                moves.append(abs(a[pid]["h"] - b[pid]["h"]))
        if moves:
            print(f"note: excluded observations move NetAdjust coordinates "
                  f"by up to {max(moves) * 1000.0:.3f} mm in this project "
                  "(their network influence, not an engine difference)")
    worst = max(diffs, key=lambda d: d[2])
    for pid, axis, d in sorted(diffs, key=lambda d: -d[2])[:10]:
        print(f"  {pid} {axis}: |diff| = {d * 1000.0:.3f} mm")
    print(f"compared {len(diffs)} coordinates; "
          f"max |diff| = {worst[2] * 1000.0:.3f} mm at {worst[0]} {worst[1]}")
    if worst[2] < 0.001:
        print("PASS: NetAdjust and GNU Gama agree within 1 mm")
        return 0
    print("FAIL: engines disagree by >= 1 mm")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
