"""Differential test vs GNU Gama (verification V6, independent engine).

Skips cleanly when gama-local is not installed, so the suite and CI stay
green everywhere; where Gama exists it is a real test: the bundled
example networks are adjusted by both engines and the adjusted
coordinates must agree within 1 mm (in practice they agree to ~0.001 mm
for the conventional example; see tools/gama_diff.py for conventions).
"""

import importlib.util
import os
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "gama_diff", ROOT / "tools" / "gama_diff.py")
gama_diff = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gama_diff)

from netadjust.engine.io import load_project  # noqa: E402

GAMA = os.environ.get("GAMA_LOCAL") or shutil.which("gama-local") or shutil.which("gama")

pytestmark = pytest.mark.skipif(
    not GAMA, reason="GNU Gama (gama-local) not installed; differential test skipped")


@pytest.mark.parametrize("example", ["example-project.json", "mixed-project.json"])
def test_netadjust_matches_gama(example, tmp_path):
    project = load_project(ROOT / "examples" / example)
    xml_text, _notes = gama_diff.project_to_gama_xml(project)
    gama_adj = gama_diff.run_gama(GAMA, xml_text, tmp_path)
    subset = gama_diff.conventional_subset(project)
    diffs = gama_diff.compare(subset, gama_adj)
    assert diffs, "no coordinates compared"
    worst = max(diffs, key=lambda d: d[2])
    assert worst[2] < 0.001, (
        f"{example}: engines disagree at {worst[0]} {worst[1]} "
        f"by {worst[2] * 1000.0:.3f} mm")
