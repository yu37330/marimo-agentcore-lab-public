from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
import backend.main as bff
from backend.projects import library
from backend.visual_exploration import ROOT
from examples.history_fixture import make_history
from examples.measurement_fixture import fixture_bytes
from shared.contracts import AnalysisPlan, AnalysisResult, ProjectRunRequest
from shared.project_library import ProjectLibrary
from shared.storage import Store


@pytest.fixture
def explorer(tmp_path, monkeypatch):
    for key in ("ARTIFACT_BUCKET", "AGENT_RUNTIME_ARN"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("AGENT_MODE", "demo")
    monkeypatch.setenv("FACTORY_EXPLORER", "1")
    repo = ProjectLibrary(Store(root=tmp_path / "store"))

    async def unexpected_runtime(*args):
        raise AssertionError("Explorer must not invoke runtime")

    monkeypatch.setattr(bff, "_execute_run", unexpected_runtime)
    bff.app.dependency_overrides[library] = lambda: repo
    try:
        with TestClient(bff.app, base_url="http://127.0.0.1:8000",
                        client=("127.0.0.1", 50000)) as client:
            yield client, repo
    finally:
        bff.app.dependency_overrides.pop(library, None)


def save_run(repo, project, data, measurement=False, mode="demo"):
    aid = uuid4()
    plan = AnalysisPlan(kind="measurement_research" if measurement else "analysis")
    result = AnalysisResult(analysis_id=aid, summary="synthetic", mode=mode,
                            plan=plan, data_sha256=sha256(data).hexdigest(),
                            artifacts={v: f"/artifacts/{aid}/{v}/index.html" for v in ("dashboard", "report", "slides")})
    repo.record_run(project.project_id, ProjectRunRequest(prompt="synthetic"), result)
    name = "measurements.json" if measurement else "sample.csv"
    target = repo.store.root / "workspaces" / str(aid) / name
    target.parent.mkdir(parents=True)
    target.write_bytes(data)
    return aid, target, f"/api/projects/{project.project_id}/runs/{aid}/exploration/"


def test_production_snapshot_read_only_and_all_days(explorer):
    client, repo = explorer
    project = repo.create("Factory")
    data = make_history((ROOT / "examples" / "sample.csv").read_bytes())
    aid, target, path = save_run(repo, project, data)
    detail = repo.detail(project.project_id).model_dump_json()
    response = client.get(path + "production")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    obj = response.json()
    assert obj["synthetic_only"] is True and obj["row_count"] == 120
    assert obj["data_sha256"] == sha256(data).hexdigest()
    latest = [r for r in obj["data"] if r["date"] == "2026-12-19"]
    assert len(latest) == 8 and sum(r["plan"] for r in latest) == 1500
    assert sum(r["actual"] for r in latest) == 1291
    assert sum(r["net_gap"] for r in latest) == 209
    assert set(obj["data"][0]) == {f["fid"] for f in obj["fields"]}
    assert client.get(path + "quality").status_code == 422
    assert target.read_bytes() == data
    assert repo.detail(project.project_id).model_dump_json() == detail


def test_measurement_tables_preserve_grain(explorer):
    client, repo = explorer
    project = repo.create("Measurements")
    data = fixture_bytes()
    aid, target, path = save_run(repo, project, data, measurement=True)
    for table, count, expected in (
        ("quality", 60, {"day","equipment","inspected","defective"}),
        ("cycles", 720, {"day","equipment","sample_id","duration_s"}),
        ("sensors", 720, {"day","equipment","sample_id","temperature_c","vibration_mm_s","current_a"}),
    ):
        response = client.get(path + table)
        assert response.status_code == 200
        obj = response.json()
        assert obj["row_count"] == count and obj["table"] == table
        assert obj["data_sha256"] == sha256(data).hexdigest()
        assert set(obj["data"][0]) == expected
    assert client.get(path + "production").status_code == 422
    assert target.read_bytes() == data


def test_integrity_and_known_fixture_not_just_digest(explorer):
    client, repo = explorer
    project = repo.create("Factory")
    sample = (ROOT / "examples" / "sample.csv").read_bytes()
    aid, target, path = save_run(repo, project, sample)
    assert client.get(path + "production").json()["row_count"] == 8
    target.write_bytes(sample + b"\n")
    assert client.get(path + "production").status_code == 409
    target.unlink()
    assert client.get(path + "production").status_code == 404
    # 新しいダイジェストに一致しても、未知のデータを返さない。
    _, _, unknown = save_run(repo, project, b"equipment,product,lane,plan,actual\nZ,P01,L1,1,0\n")
    assert client.get(unknown + "production").status_code == 409
    _, _, unknown_measure = save_run(repo, project, fixture_bytes() + b" ", measurement=True)
    assert client.get(unknown_measure + "quality").status_code == 409
    _, _, too_big = save_run(repo, project, b"x" * 512001)
    assert client.get(too_big + "production").status_code == 409


def test_scope_demo_and_cloud_guards(explorer, monkeypatch):
    client, repo = explorer
    project = repo.create("Factory")
    other = repo.create("Other")
    sample = (ROOT / "examples" / "sample.csv").read_bytes()
    aid, _, path = save_run(repo, project, sample)
    assert client.get("/api/visual-exploration").json() == {"enabled": True}
    assert client.get(f"/api/projects/{other.project_id}/runs/{aid}/exploration/production").status_code == 404
    assert client.get(path + "arbitrary").status_code == 422
    assert client.get(path + "production", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.get(path + "production", headers={"Host": "outside.example"}).status_code == 503
    _, _, claude = save_run(repo, project, sample, mode="claude")
    assert client.get(claude + "production").status_code == 409
    monkeypatch.delenv("FACTORY_EXPLORER")
    assert client.get("/api/visual-exploration").json() == {"enabled": False}
    assert client.get(path + "production").status_code == 503
    monkeypatch.setenv("FACTORY_EXPLORER", "1")
    monkeypatch.setenv("ARTIFACT_BUCKET", "not-used")
    assert client.get("/api/visual-exploration").json() == {"enabled": False}
    assert client.get(path + "production").status_code == 503
