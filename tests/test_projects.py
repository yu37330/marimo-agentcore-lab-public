from hashlib import sha256
from uuid import uuid4
import asyncio
import pytest
from fastapi.testclient import TestClient
import backend.main as bff
from backend.projects import library
from shared.contracts import AnalysisPlan, AnalysisResult, RunRequest
from shared.project_library import ProjectLibrary
from shared.storage import Store
from agentcore.exporter import load_inputs
from agentcore.planner import plan

@pytest.fixture
def project_client(tmp_path, monkeypatch):
    store = Store(root=tmp_path / "store")
    repo = ProjectLibrary(store)
    calls = []
    async def fake_runtime(payload):
        calls.append(payload)
        previous = AnalysisPlan(dimension="equipment") if payload.parent_analysis_id else None
        selected = await plan(payload.prompt, previous)
        return AnalysisResult(
            analysis_id=payload.analysis_id, summary="synthetic", mode="demo",
            artifacts={view:f"/artifacts/{payload.analysis_id}/{view}/index.html" for view in ("dashboard","report","slides")},
            plan=selected, data_sha256="a"*64,
        )
    monkeypatch.setattr(bff, "_execute_run", fake_runtime)
    bff.app.dependency_overrides[library] = lambda: ProjectLibrary(store)
    try:
        with TestClient(bff.app) as client:
            yield client, calls, repo
    finally:
        bff.app.dependency_overrides.pop(library, None)

def test_library_and_branch(project_client):
    client, calls, repo = project_client
    project = client.post("/api/projects", json={"title":"Factory A"}).json()
    root = f"/api/projects/{project['project_id']}"
    first = client.post(root+"/runs", json={"prompt":"設備別"}).json()
    second = client.post(root+"/runs", json={"prompt":"品番別", "parent_analysis_id":first["analysis_id"]}).json()
    assert len(calls) == 2
    assert calls[1].expected_data_sha256 == "a"*64
    assert second["parent_analysis_id"] == first["analysis_id"]
    assert second["result"]["plan"]["dimension"] == "product"
    mark = client.post(root+"/bookmarks", json={"analysis_id":first["analysis_id"],"view":"report","title":"Weekly report"})
    assert mark.status_code == 201
    # APIを読み直しても履歴とブックマークが残り、Runtimeは呼ばれない。
    detail = client.get(root).json()
    assert len(detail["runs"]) == 2
    assert detail["bookmarks"][0]["analysis_id"] == first["analysis_id"]
    assert detail["runs"][1]["result"]["artifacts"]["report"].endswith("/report/index.html")
    assert client.get("/api/projects").json()[0]["title"] == "Factory A"
    assert len(calls) == 2

def test_cross_project_parent_and_bookmark_rejected(project_client):
    client, calls, _ = project_client
    p1 = client.post("/api/projects",json={"title":"A"}).json()["project_id"]
    p2 = client.post("/api/projects",json={"title":"B"}).json()["project_id"]
    run = client.post(f"/api/projects/{p1}/runs",json={"prompt":"設備別"}).json()
    assert client.post(f"/api/projects/{p2}/runs",json={"prompt":"品番別","parent_analysis_id":run["analysis_id"]}).status_code == 404
    assert client.post(f"/api/projects/{p2}/bookmarks",json={"analysis_id":run["analysis_id"],"view":"dashboard","title":"X"}).status_code == 404
    assert len(calls)==1

def test_failure_not_recorded(project_client, monkeypatch):
    client, calls, _ = project_client
    from fastapi import HTTPException
    async def fail(payload):
        raise HTTPException(502, "failed")
    monkeypatch.setattr(bff,"_execute_run",fail)
    pid = client.post("/api/projects",json={"title":"A"}).json()["project_id"]
    assert client.post(f"/api/projects/{pid}/runs",json={"prompt":"設備別"}).status_code == 502
    assert client.get(f"/api/projects/{pid}").json()["runs"] == []

def test_project_input_validation(project_client):
    client, _, _ = project_client
    assert client.post("/api/projects",json={"title":"  "}).status_code == 422
    assert client.get(f"/api/projects/{uuid4()}").status_code == 404

def test_snapshot_restore_and_digest(tmp_path):
    parent_id = uuid4()
    store = Store(root=tmp_path / "store")
    sample=b"equipment,product,lane,plan,actual\nA,P,L,10,8\n"
    source=tmp_path/"data.csv"
    source.write_bytes(sample)
    store.put(f"workspaces/{parent_id}/sample.csv",source)
    source.write_text('{"dimension":"lane"}',encoding="utf-8")
    store.put(f"workspaces/{parent_id}/plan.json",source)
    request=RunRequest(prompt="もう一度",analysis_id=uuid4(),parent_analysis_id=parent_id,expected_data_sha256=sha256(sample).hexdigest())
    restored, previous=load_inputs(request,store)
    assert restored==sample and previous.dimension=="lane"
    assert asyncio.run(plan("もう一度",previous)).dimension=="lane"
    with pytest.raises(ValueError,match="digest"):
        load_inputs(request.model_copy(update={"expected_data_sha256":"b"*64}),store)

def test_immutable_metadata(tmp_path):
    store = Store(root=tmp_path)
    store.put_record("projects/index/test.json", b'{"x":1}')
    with pytest.raises(FileExistsError):
        store.put_record("projects/index/test.json", b'{"x":2}')
    assert store.read_bytes("projects/index/test.json")==b'{"x":1}'

def test_aws_library_requires_explicit_scope(monkeypatch):
    from fastapi import HTTPException
    monkeypatch.setenv("ARTIFACT_BUCKET","example")
    monkeypatch.delenv("PROJECT_LIBRARY_SCOPE",raising=False)
    with pytest.raises(HTTPException) as exc:
        library()
    assert exc.value.status_code==503

def test_parent_digest_mismatch_not_published(project_client, monkeypatch):
    client, calls, _ = project_client
    pid = client.post("/api/projects",json={"title":"A"}).json()["project_id"]
    root=f"/api/projects/{pid}"
    first=client.post(root+"/runs",json={"prompt":"設備別"}).json()
    async def wrong_snapshot(payload):
        return AnalysisResult(
            analysis_id=payload.analysis_id,summary="wrong snapshot",mode="demo",
            artifacts={"dashboard":"/artifacts/untrusted"},
            plan=AnalysisPlan(dimension="product"),data_sha256="b"*64,
        )
    monkeypatch.setattr(bff,"_execute_run",wrong_snapshot)
    assert client.post(root+"/runs",json={"prompt":"品番別","parent_analysis_id":first["analysis_id"]}).status_code == 502
    assert len(client.get(root).json()["runs"])==1
