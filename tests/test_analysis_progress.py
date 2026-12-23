import asyncio
import json
from threading import Event
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
import backend.main as bff
from backend.projects import library
from shared.contracts import AnalysisPlan, AnalysisResult, ProjectRunRequest, RunRequest
from shared.progress import ProgressClaim, ProgressJournal, runtime_reporter, now
from shared.project_library import ProjectLibrary
from shared.storage import Store
from agentcore import exporter

VIEWS=("dashboard","report","slides")

def result(payload, digest="a"*64):
    return AnalysisResult(analysis_id=payload.analysis_id,summary="synthetic",mode="demo",
                          plan=AnalysisPlan(),data_sha256=digest,
                          artifacts={view:f"/artifacts/{payload.analysis_id}/{view}/index.html" for view in VIEWS})

@pytest.fixture
def progress_client(tmp_path,monkeypatch):
    for key in ("ARTIFACT_BUCKET","AGENT_RUNTIME_ARN"):
        monkeypatch.delenv(key,raising=False)
    monkeypatch.setenv("FACTORY_PROGRESS","1")
    monkeypatch.setenv("AGENT_MODE","demo")
    store=Store(root=tmp_path/"store")
    repo=ProjectLibrary(store)
    bff.app.dependency_overrides[library]=lambda:repo
    try:
        with TestClient(bff.app,client=("127.0.0.1",50000)) as client:
            yield client,repo
    finally:
        bff.app.dependency_overrides.pop(library,None)

def job_path(repo):
    project=repo.create("Factory")
    job_id=uuid4()
    return project,job_id,f"/api/projects/{project.project_id}/analysis-jobs/{job_id}"

def sse(response):
    assert response.status_code==200
    assert response.headers["content-type"].startswith("text/event-stream")
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]

def test_progress_idempotency_replay_scope_and_success(progress_client,monkeypatch):
    client,repo=progress_client
    project,job_id,path=job_path(repo)
    other=repo.create("Other")
    calls=[]
    started,release=Event(),Event()
    async def fake(payload):
        calls.append(payload)
        report=runtime_reporter(payload,repo.store)
        for stage in ("snapshot_loaded","plan_selected","calculated"):
            report(stage)
        started.set()
        for _ in range(250):
            if release.is_set():break
            await asyncio.sleep(.02)
        else:raise RuntimeError("test release timeout")
        for stage in ("exported","verified","published"):
            report(stage)
        return result(payload)
    monkeypatch.setattr(bff,"_execute_run",fake)
    body={"prompt":"設備別"}
    try:
        assert client.get("/api/analysis-progress").json()=={"enabled":True}
        assert client.post(path,json=body).status_code==202
        assert started.wait(3)
        snapshot=client.get(path).json()
        assert snapshot["status"]=="running"
        assert [e["stage"] for e in snapshot["events"]]==[
            "accepted","runtime_started","snapshot_loaded","plan_selected","calculated"]
        assert client.post(path,json=body).status_code==202
        assert client.post(path,json={"prompt":"品番別"}).status_code==409
        assert client.get(f"/api/projects/{other.project_id}/analysis-jobs/{job_id}").status_code==404
        assert client.post(f"/api/projects/{project.project_id}/analysis-jobs/{uuid4()}",json=body).status_code==409
        assert repo.detail(project.project_id).runs==[]
    finally:
        release.set()
    events=sse(client.get(path+"/events",headers={"Last-Event-ID":"5"}))
    assert [e["stage"] for e in events]==["exported","verified","published","runtime_returned","completed"]
    assert [e["seq"] for e in events]==list(range(6,11))
    assert client.get(path).json()["status"]=="completed"
    assert client.post(path,json=body).json()["status"]=="completed"
    assert len(calls)==1 and calls[0].analysis_id==job_id
    assert len(repo.detail(project.project_id).runs)==1

def test_failure_and_interrupted_claim_never_reexecute(progress_client,monkeypatch):
    client,repo=progress_client
    project,job_id,path=job_path(repo)
    calls=[]
    async def fail(payload):
        calls.append(payload)
        runtime_reporter(payload,repo.store)("snapshot_loaded")
        raise RuntimeError("private runtime details")
    monkeypatch.setattr(bff,"_execute_run",fail)
    body={"prompt":"設備別"}
    assert client.post(path,json=body).status_code==202
    response=client.get(path+"/events")
    events=sse(response)
    assert events[-1]["stage"]=="failed"
    assert "private runtime details" not in response.text
    assert client.post(path,json=body).json()["status"]=="failed"
    assert repo.detail(project.project_id).runs==[]
    assert len(calls)==1
    # 模擬プロセス再起動。claimのみ存在し、アクティブタスクは存在しない。
    stale=uuid4()
    request=ProjectRunRequest(**body)
    journal=ProgressJournal(repo.store,stale)
    journal.claim(ProgressClaim(project_id=project.project_id,request=request,
                  payload=RunRequest(analysis_id=stale,report_progress=True,**body),accepted_at=now()))
    stale_path=f"/api/projects/{project.project_id}/analysis-jobs/{stale}"
    assert client.get(stale_path).json()["status"]=="interrupted"
    assert client.post(stale_path,json=body).json()["status"]=="interrupted"
    assert sse(client.get(stale_path+"/events"))[-1]["stage"]=="interrupted"
    assert len(calls)==1

def test_saved_record_reconciles_missing_terminal_event(progress_client):
    client,repo=progress_client
    project,job_id,path=job_path(repo)
    request=ProjectRunRequest(prompt="設備別")
    payload=RunRequest(analysis_id=job_id,prompt=request.prompt,report_progress=True)
    journal=ProgressJournal(repo.store,job_id)
    journal.claim(ProgressClaim(project_id=project.project_id,request=request,payload=payload,accepted_at=now()))
    journal.emit("runtime_started")
    journal.emit("runtime_returned")
    repo.record_run(project.project_id,request,result(payload))
    snap=client.get(path).json()
    assert snap["status"]=="completed" and snap["events"][-1]["stage"]=="completed"
    assert client.post(path,json={"prompt":request.prompt}).json()["status"]=="completed"

def test_parent_provenance_and_guards(progress_client,monkeypatch):
    client,repo=progress_client
    project,job_id,path=job_path(repo)
    other=repo.create("Other")
    parent_payload=RunRequest(analysis_id=uuid4(),prompt="設備別")
    parent=repo.record_run(other.project_id,ProjectRunRequest(prompt="設備別"),result(parent_payload))
    assert client.post(path,json={"prompt":"品番別","parent_analysis_id":str(parent.analysis_id)}).status_code==404
    assert client.post(path,json={"prompt":"設備別"},headers={"Origin":"https://example.invalid"}).status_code==403
    monkeypatch.setenv("FACTORY_PROGRESS","0")
    assert client.get("/api/analysis-progress").json()=={"enabled":False}
    assert client.post(path,json={"prompt":"設備別"}).status_code==503
    monkeypatch.setenv("FACTORY_PROGRESS","1")
    monkeypatch.setenv("AGENT_MODE","claude")
    assert client.get("/api/analysis-progress").json()=={"enabled":False}
    monkeypatch.setenv("AGENT_MODE","demo")
    monkeypatch.setenv("AGENT_RUNTIME_ARN","example")
    assert client.get("/api/analysis-progress").json()=={"enabled":False}
    assert client.post(path,json={"prompt":"設備別"}).status_code==503

def test_actual_export_pipeline_reports_only_observed_stages(tmp_path,monkeypatch):
    monkeypatch.setenv("AGENT_MODE","demo")
    store=Store(root=tmp_path/"store")
    repo=ProjectLibrary(store)
    project=repo.create("Synthetic")
    payload=RunRequest(analysis_id=uuid4(),prompt="設備別",report_progress=True)
    journal=ProgressJournal(store,payload.analysis_id)
    journal.claim(ProgressClaim(project_id=project.project_id,request=ProjectRunRequest(prompt=payload.prompt),
                                payload=payload,accepted_at=now()))
    journal.emit("runtime_started")
    def fake_export(work,selected,**kwargs):
        assert journal.events(journal.read_claim())[-1].stage=="calculated"
        for view in VIEWS:
            p=work/"dist"/view
            p.mkdir(parents=True)
            (p/"index.html").write_text("synthetic test fixture")
    def fake_verify(work,selected,rows,computed):
        assert journal.events(journal.read_claim())[-1].stage=="exported"
        assert computed["planned"]>0
    monkeypatch.setattr(exporter,"export_views",fake_export)
    monkeypatch.setattr(exporter,"verify_exports",fake_verify)
    output=asyncio.run(exporter.run_analysis(payload,store))
    assert output.data_sha256 and output.mode=="demo"
    assert [e.stage for e in journal.events(journal.read_claim())]==[
        "accepted","runtime_started","snapshot_loaded","plan_selected","calculated","exported","verified","published"]
    assert all((store.root/"artifacts"/str(payload.analysis_id)/view/"index.html").exists() for view in VIEWS)
    with pytest.raises(ValueError,match="payload mismatch"):
        runtime_reporter(payload.model_copy(update={"prompt":"different"}),store)
