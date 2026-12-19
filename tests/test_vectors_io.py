"""GNSS vector data model + I/O tests (v1.1 M2). No engine use yet."""

import json
from pathlib import Path

import pytest

from netadjust.engine import GpsVectorObs, Point, Project
from netadjust.engine.io import load_project, project_to_dict, save_project_json

COV = (0.0001, 0.00002, 0.00001, 0.00012, -0.00001, 0.0004)


def _project_with_vector() -> Project:
    proj = Project(name="vec")
    proj.points["A"] = Point("A", 1000.0, 1000.0, h=100.0,
                             fixed_e=True, fixed_n=True, fixed_h=True)
    proj.points["B"] = Point("B", 1200.0, 1000.0, h=101.25)
    proj.observations.append(GpsVectorObs("A", "B", 200.01, 0.02, 1.25, COV))
    return proj


def test_json_roundtrip_preserves_vector():
    proj = _project_with_vector()
    data = project_to_dict(proj)
    vec = next(o for o in data["observations"] if o["type"] == "gps_vector")
    assert vec["cov"]["en"] == pytest.approx(COV[1])
    back = Project(name="x")
    from netadjust.engine.io import project_from_dict

    back = project_from_dict(json.loads(json.dumps(data)))
    obs = next(o for o in back.observations if o.kind == "gps_vector")
    assert isinstance(obs, GpsVectorObs)
    assert (obs.frm, obs.to) == ("A", "B")
    assert obs.d_e == pytest.approx(200.01)
    assert tuple(obs.cov) == pytest.approx(COV)
    assert obs.sigma_h == pytest.approx(0.02)


def test_json_cov_as_list_accepted():
    from netadjust.engine.io import project_from_dict

    data = {
        "name": "v", "points": [{"id": "A", "e": 0, "n": 0}, {"id": "B", "e": 1, "n": 1}],
        "observations": [{"type": "gps_vector", "from": "A", "to": "B",
                          "d_e": 1.0, "d_n": 1.0, "d_h": 0.5, "cov": list(COV)}],
    }
    proj = project_from_dict(data)
    assert proj.obs_vectors()[0].cov == pytest.approx(COV)


def test_old_project_file_still_loads():
    example = Path(__file__).parent.parent / "examples" / "example-project.json"
    proj = load_project(example)
    assert proj.obs_vectors() == []
    assert len(proj.points) == 5


def test_csv_bundle_with_vectors(tmp_path):
    (tmp_path / "points.csv").write_text(
        "id,e,n,h,fixed_e,fixed_n,fixed_h\n"
        "A,1000,1000,100,true,true,true\n"
        "B,1200,1000,101.25,,,\n"
    )
    (tmp_path / "observations.csv").write_text("type,from,to,value,sigma\n")
    (tmp_path / "vectors.csv").write_text(
        "from,to,d_e,d_n,d_h,cov_ee,cov_en,cov_eh,cov_nn,cov_nh,cov_hh\n"
        "A,B,200.01,0.02,1.25,0.0001,0.00002,0.00001,0.00012,-0.00001,0.0004\n"
    )
    proj = load_project(tmp_path)
    vecs = proj.obs_vectors()
    assert len(vecs) == 1
    assert vecs[0].cov == pytest.approx(COV)


def test_cov_validation():
    with pytest.raises(ValueError):
        GpsVectorObs("A", "B", 1.0, 1.0, 0.0, (0.0, 0.0, 0.0, 0.0001, 0.0, 0.0004))
    with pytest.raises(ValueError):
        GpsVectorObs("A", "B", 1.0, 1.0, 0.0, (0.0001, 0.0, 0.0))
