import json
from hashlib import sha256
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from backend import workspace as w
from backend.projects import library
import backend.main as bff
from shared.contracts import AnalysisResult
from shared.investigation_library import InvestigationLibrary
from shared.monitoring_contracts import MonitorRequest
from agentcore.monitoring import check_once
from examples.investigation_engine import snapshot_context
from examples.visual_exploration_engine import calculate
from shared.investigation_contracts import ExplorationSpec
from tests.test_improvement import setup_case
from tests.test_investigation import request


@pytest.fixture(autouse=True)
def local(monkeypatch):
    monkeypatch.setenv("AGENT_MODE","demo")
    monkeypatch.delenv("ARTIFACT_BUCKET",raising=False)
    monkeypatch.delenv("AGENT_RUNTIME_ARN",raising=False)


def fake_export(calls):
    def render(req,plan,data,store):
        calls.append(req.analysis_id)
        path=store.root/"workspaces"/str(req.analysis_id)
        path.mkdir(parents=True)
        (path/"sample.csv").write_bytes(data)
        (path/"plan.json").write_text(plan.model_dump_json(),encoding="utf-8")
        for view in ("dashboard","report","slides"):
            p=store.root/"artifacts"/str(req.analysis_id)/view
            p.mkdir(parents=True)
            (p/"index.html").write_text("Synthetic renderer test double")
        return AnalysisResult(analysis_id=req.analysis_id,plan=plan,mode="demo",summary="test renderer",
                              data_sha256=sha256(data).hexdigest(),
                              artifacts={v:f"/artifacts/{req.analysis_id}/{v}/index.html" for v in ("dashboard","report","slides")})
    return render


def test_checkpoint_exact_historical_revision_and_read_only(tmp_path):
    repo,pid,parent,iid,_=setup_case(tmp_path)
    inv=InvestigationLibrary(repo)
    original=inv.detail(pid,iid)
    spec=w.ExplorationView(table="production",spec=ExplorationSpec(kind="bar",x="equipment",y="attainment",
                                      agg="ratio",filters={"date":"2026-12-19"}))
    saved=w.save_workspace(repo,pid,w.SaveWorkspace(title="設備分析",analysis_id=parent.analysis_id,
                      view="exploration",exploration=spec,investigation_id=iid))
    assert saved["investigation_revision"]==original.revision
    inv.append(pid,iid,request(original.revision,"note",text="後から追記"))
    restored=w.restore_workspace(repo,pid,saved["workspace_id"])
    assert restored["checkpoint"]==saved
    assert restored["investigation"].events==original.events
    assert restored["investigation"].iteration_export_available is False
    assert inv.detail(pid,iid).revision==original.revision+1
    assert w.list_workspaces(repo,pid)==[saved]
    other=repo.create("other").project_id
    with pytest.raises(FileNotFoundError):w.restore_workspace(repo,other,saved["workspace_id"])
    with pytest.raises(ValueError):w.save_workspace(repo,pid,w.SaveWorkspace(title="x",analysis_id=parent.analysis_id,
              view="exploration",exploration=w.ExplorationView(table="quality",spec=spec.spec)))
    p=repo.store.root/"workspaces"/str(parent.analysis_id)/"sample.csv"
    p.write_bytes(b"changed")
    with pytest.raises(ValueError,match="digest mismatch"):w.restore_workspace(repo,pid,saved["workspace_id"])


def test_replay_preserves_plan_and_source_on_new_snapshot(tmp_path,monkeypatch):
    repo,pid,parent,iid,_=setup_case(tmp_path)
    before=repo.run(pid,parent.analysis_id)
    calls=[]
    monkeypatch.setattr(w,"render_available",lambda:True)
    monkeypatch.setattr(w,"render",fake_export(calls))
    preview=w.replay_preview(repo,pid,parent.analysis_id)
    assert preview["source_as_of"]=="2026-12-19" and preview["target_as_of"]=="2026-12-20"
    assert preview["before"]["actual"]==1291 and preview["after"]["actual"]==1388
    assert preview["change_pp"]==6.46 or preview["change_pp"]==6.47
    req=w.ReplayRequest(target_data_sha256=preview["target_data_sha256"],recipe_sha256=preview["recipe_sha256"])
    with pytest.raises(ValueError,match="preview changed"):w.replay(repo,pid,parent.analysis_id,req.model_copy(update={"recipe_sha256":"0"*64}))
    result=w.replay(repo,pid,parent.analysis_id,req)
    assert result.parent_analysis_id is None and result.origin.kind=="replay" and result.origin.source_id==parent.analysis_id
    assert result.result.plan==parent.result.plan and result.result.data_sha256!=parent.result.data_sha256
    assert w.replay(repo,pid,parent.analysis_id,req)==result and len(calls)==1
    assert repo.run(pid,parent.analysis_id)==before
    ctx,data=snapshot_context(repo,pid,result.analysis_id)
    assert ctx.as_of=="2026-12-20" and ctx.records["production"]==128
    calc,*_=calculate(data,"production",ExplorationSpec(kind="bar",x="equipment",y="attainment",agg="ratio",filters={"date":"2026-12-20"}))
    assert calc["overall"]["value"]==100*1388/1500
    assert not w.replay_preview(repo,pid,result.analysis_id)["available"]


def test_monitor_import_pins_actual_check_and_is_idempotent(tmp_path,monkeypatch):
    from datetime import date
    repo,pid,_,_,_=setup_case(tmp_path)
    calls=[]
    monkeypatch.setattr(w,"render_available",lambda:True)
    monkeypatch.setattr(w,"render",fake_export(calls))
    record=check_once(MonitorRequest(as_of=date(2026,12,19)),repo.store)
    assert record.status=="alert"
    result=w.import_monitor(repo,pid,record.check_id)
    assert result.origin.kind=="monitor" and result.origin.source_id==record.check_id
    assert result.result.plan.kind=="anomaly"
    assert result.result.data_sha256==record.data_sha256
    assert w.import_monitor(repo,pid,record.check_id)==result and len(calls)==1
    assert w.replay_preview(repo,pid,result.analysis_id)["available"]
    no=check_once(MonitorRequest(as_of=date(2026,12,5)),repo.store)
    assert no.status!="alert"
    with pytest.raises(ValueError,match="completed alert"):w.import_monitor(repo,pid,no.check_id)


def test_http_guard_and_nonrendering_preview(tmp_path,monkeypatch):
    repo,pid,parent,iid,_=setup_case(tmp_path)
    bff.app.dependency_overrides[library]=lambda:repo
    path=f"/api/projects/{pid}"
    try:
        with TestClient(bff.app,base_url="http://127.0.0.1:8000",client=("127.0.0.1",50000)) as c:
            assert c.get("/api/workspace-capability").json()["enabled"]
            body={"title":"保存","analysis_id":str(parent.analysis_id),"investigation_id":str(iid)}
            assert c.post(path+"/workspace-saves",json=body,headers={"Origin":"https://outside.example"}).status_code==403
            resp=c.post(path+"/workspace-saves",json=body)
            assert resp.status_code==201,resp.text
            wid=resp.json()["workspace_id"]
            assert c.get(path+"/workspace-saves/"+wid).json()["checkpoint"]==resp.json()
            p=c.get(path+f"/runs/{parent.analysis_id}/replay-preview").json()
            assert p["available"] and p["after"]["actual"]==1388
            monkeypatch.setattr(w,"render_available",lambda:False)
            assert c.post(path+f"/runs/{parent.analysis_id}/replay",json={k:p[k] for k in ("target_data_sha256","recipe_sha256")}).status_code==409
            assert not repo.store.list_keys(f"projects/{pid}/workspace-claims/")
            monkeypatch.setenv("AGENT_RUNTIME_ARN","example")
            assert not c.get("/api/workspace-capability").json()["enabled"]
            assert c.get(path+"/workspace-saves").status_code==503
    finally:bff.app.dependency_overrides.pop(library,None)
