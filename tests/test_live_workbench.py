from datetime import timedelta
from pathlib import Path
from uuid import uuid4
from unittest.mock import Mock
import json
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.requests import Request

from backend import live_workbench as live
from backend import live_routes
from shared.contracts import AnalysisPlan,RevisionLineage,ProjectRunRequest
from shared.project_library import ProjectLibrary
from examples.measurement_fixture import fixture_bytes
from tests.test_template_library import setup_parent,fake_result

@pytest.fixture
def owned(tmp_path,monkeypatch):
    repo,pid,parent=setup_parent(tmp_path)
    manager=live.LiveManager()
    process=Mock()
    process.poll.return_value=None
    stopped=[]
    def stop(p):
        stopped.append(p)
        p.poll.return_value=0
    monkeypatch.setattr(live,"studio",Mock())
    monkeypatch.setattr(live,"launch",lambda w,t:(process,"http://127.0.0.1:45678"))
    monkeypatch.setattr(live,"terminate_owned",stop)
    yield repo,pid,parent,manager,process,stopped
    manager.shutdown()

def test_start_is_scoped_and_duplicate_reused(owned):
    repo,pid,parent,manager,process,stopped=owned
    s=manager.start(repo,pid,parent.analysis_id)
    assert s.status=="ready" and s.editor_url.startswith("http://127.0.0.1:45678/?access_token=")
    assert manager.current.work.is_dir()
    assert manager.current.token_file.is_file()
    assert live.studio.call_count==2
    assert manager.start(repo,pid,parent.analysis_id).session_id==s.session_id
    assert live.studio.call_count==2
    other=repo.create("other").project_id
    with pytest.raises(FileNotFoundError):manager.start(repo,other,parent.analysis_id)
    with pytest.raises(FileNotFoundError):manager.close(repo,other,s.session_id)
    with pytest.raises(FileNotFoundError):manager.close(repo,pid,uuid4())
    assert manager.close(repo,pid,s.session_id).status=="closed"
    assert not manager.current.token_file.exists()
    assert stopped==[process]

def test_edited_receipt_save_closes_and_reuses(owned,monkeypatch):
    repo,pid,parent,manager,process,stopped=owned
    s=manager.start(repo,pid,parent.analysis_id)
    pair=Mock()
    pair.json.return_value={"request":{"channel":"selection"}}
    monkeypatch.setattr(live,"pair_for",lambda s:pair)
    apply=Mock(return_value={"focus":"A"})
    monkeypatch.setattr(live,"apply_revision",apply)
    with pytest.raises(live.LiveConflict,match="before saving"):manager.save(repo,pid,s.session_id)
    edited=manager.apply(repo,pid,s.session_id)
    assert edited.status=="edited" and edited.focus=="A"
    with pytest.raises(live.LiveConflict):manager.apply(repo,pid,s.session_id)
    calls=[]
    def publish(r,p,parent_id,work):
        assert not manager.current.token_file.exists()
        assert process.poll() is not None
        calls.append(parent_id)
        return r.record_run(p,ProjectRunRequest(prompt="Lens edit",parent_analysis_id=parent_id),
            fake_result(uuid4(),AnalysisPlan(kind="measurement_research",quality_focus="A")),
            lineage=RevisionLineage(source="lens_import",lens_request_id="test",receipt_sha256="a"*64))
    monkeypatch.setattr(live,"import_revision",publish)
    result=manager.save(repo,pid,s.session_id)
    assert manager.get(repo,pid).status=="saved" and manager.get(repo,pid).editor_url is None
    assert manager.save(repo,pid,s.session_id)==result
    assert calls==[parent.analysis_id] and apply.call_count==1

def test_missing_selection_is_not_a_mutation(owned,monkeypatch):
    repo,pid,parent,manager,process,stopped=owned
    s=manager.start(repo,pid,parent.analysis_id)
    pair=Mock();pair.json.return_value={"request":None}
    monkeypatch.setattr(live,"pair_for",lambda s:pair)
    apply=Mock(side_effect=AssertionError("Must not edit"))
    monkeypatch.setattr(live,"apply_revision",apply)
    with pytest.raises(live.LiveConflict,match="Select a chart"):
        manager.apply(repo,pid,s.session_id)
    assert manager.get(repo,pid).status=="ready" and not apply.called
    with pytest.raises(ValueError):manager.apply(repo,pid,s.session_id,"unsupported")
    assert manager.get(repo,pid).status=="ready"

def test_unknown_mutation_stops_without_retry(owned,monkeypatch):
    repo,pid,parent,manager,process,stopped=owned
    s=manager.start(repo,pid,parent.analysis_id)
    monkeypatch.setattr(live,"pair_for",lambda s:Mock())
    apply=Mock(side_effect=RuntimeError("unknown outcome"))
    monkeypatch.setattr(live,"apply_revision",apply)
    with pytest.raises(RuntimeError):manager.apply(repo,pid,s.session_id,"設備Aの不良率推移を表示して")
    assert manager.get(repo,pid).status=="failed" and manager.get(repo,pid).editor_url is None
    assert stopped==[process]
    with pytest.raises(live.LiveConflict):manager.apply(repo,pid,s.session_id)
    assert apply.call_count==1

def test_expired_session_cannot_edit(owned):
    repo,pid,parent,manager,process,stopped=owned
    s=manager.start(repo,pid,parent.analysis_id)
    manager.current.deadline=live.now()-timedelta(seconds=1)
    view=manager.get(repo,pid)
    assert view.status=="expired" and view.editor_url is None and not manager.current.token_file.exists()
    with pytest.raises(live.LiveConflict):manager.apply(repo,pid,s.session_id)

def test_local_guard_and_http_contract(monkeypatch):
    from backend.main import app
    c=TestClient(app,base_url="http://127.0.0.1")
    pid=uuid4()
    monkeypatch.delenv("FACTORY_LIVE_WORKBENCH",raising=False)
    assert c.get(f"/api/projects/{pid}/live").status_code==503
    monkeypatch.setenv("FACTORY_LIVE_WORKBENCH","1")
    monkeypatch.setattr(live_routes.sys,"platform","linux")
    def request(host="127.0.0.1:8000",origin=None,client="127.0.0.1",site="same-origin"):
        headers=[(b"host",host.encode()),(b"sec-fetch-site",site.encode())]
        if origin:headers.append((b"origin",origin.encode()))
        return Request({"type":"http","method":"GET","path":"/","headers":headers,"client":(client,1)})
    for bad in (request(host="attacker.example"),request(origin="http://evil.example"),request(client="192.0.2.1"),request(site="cross-site")):
        with pytest.raises(Exception) as e:live_routes.live_repo(bad)
        assert e.value.status_code==403
    monkeypatch.setenv("AGENT_RUNTIME_ARN","dummy")
    with pytest.raises(Exception) as e:live_routes.live_repo(request())
    assert e.value.status_code==503

def test_api_uses_registered_session_and_no_cache(owned,monkeypatch):
    repo,pid,parent,manager,process,stopped=owned
    app=FastAPI()
    app.include_router(live_routes.make_live_router(lambda r:r,controller=manager))
    app.dependency_overrides[live_routes.live_repo]=lambda:repo
    c=TestClient(app)
    path=f"/api/projects/{pid}/live"
    assert c.get(path).json() is None
    assert c.post(path,json={"parent_analysis_id":str(parent.analysis_id),"path":"/tmp/unrelated"}).status_code==422
    r=c.post(path,json={"parent_analysis_id":str(parent.analysis_id)})
    assert r.status_code==200,r.text
    assert r.headers["cache-control"]=="no-store"
    sid=r.json()["session_id"]
    assert c.get(path).json()["session_id"]==sid
    assert c.post(f"{path}/{uuid4()}/close").status_code==404
    assert c.post(f"{path}/{sid}/close").json()["status"]=="closed"
    assert c.get(path).json()["editor_url"] is None

def test_environment_allowlist(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID","test")
    monkeypatch.setenv("ANTHROPIC_API_KEY","test")
    monkeypatch.setenv("OPENAI_API_KEY","test")
    monkeypatch.setenv("UV_CACHE_DIR","/tmp/test-cache")
    env=live.child_env()
    assert not {"AWS_ACCESS_KEY_ID","ANTHROPIC_API_KEY","OPENAI_API_KEY"} & set(env)
    assert env["UV_CACHE_DIR"]=="/tmp/test-cache"
