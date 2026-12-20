import asyncio
import json
from hashlib import sha256
from uuid import uuid4
from pathlib import Path
from unittest.mock import Mock
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

import backend.main as bff
from backend.projects import library
from shared.contracts import AnalysisPlan,AnalysisResult,RunRequest,ProjectRunRequest,RevisionLineage
from shared.project_library import ProjectLibrary
from shared.storage import Store
from shared.template_library import TemplateLibrary,TemplateCreate,ApproveRequest
from shared.revision_recipe import recipe_digest
from agentcore import exporter
from examples.measurement_fixture import fixture_bytes
from examples.measurement_engine import research_measurements
from examples.lens_revision_engine import revise_report
from scripts import import_lens_revision as importer
from scripts.lens_revision_lab import prepare,source_for

def fake_result(aid,plan,digest=None):
    return AnalysisResult(analysis_id=aid,summary="test",mode="demo",plan=plan,
        data_sha256=digest or sha256(fixture_bytes()).hexdigest(),
        recipe_sha256=recipe_digest() if plan.quality_focus else None,
        artifacts={v:f"/artifacts/{aid}/{v}/index.html" for v in ("dashboard","report","slides")})

def setup_parent(tmp_path):
    repo=ProjectLibrary(Store(root=tmp_path/"store"))
    pid=repo.create("Synthetic measurement").project_id
    aid=uuid4()
    plan=AnalysisPlan(kind="measurement_research")
    p=tmp_path/"data"
    p.write_bytes(fixture_bytes());repo.store.put(f"workspaces/{aid}/measurements.json",p)
    p.write_bytes(plan.model_dump_json().encode());repo.store.put(f"workspaces/{aid}/plan.json",p)
    parent=repo.record_run(pid,ProjectRunRequest(prompt="測定データのAuto Research",dataset="measurements"),fake_result(aid,plan))
    return repo,pid,parent

def setup_receipt(tmp_path,repo,parent):
    # 単体テストのみに使う合成receipt。本物のLens選択は別の実機smokeで検証。
    work=prepare(tmp_path/"live",repo.store.root/"workspaces"/str(parent.analysis_id))
    (work/"analysis.py").write_text(source_for(work,"A"),encoding="utf-8")
    record={"note":"設備Aの不良率推移を表示して","focus":"A","channel":"selection",
        "request_id":"selection-test","selection_id":"selection-test","request_revision":3,
        "receipt":{"resolved":4,"diagnostics":[]},"live_verified":True,
        "data_sha256":parent.result.data_sha256,"report":revise_report(research_measurements(fixture_bytes()),"A")}
    (work/"revision.json").write_text(json.dumps(record,ensure_ascii=False),encoding="utf-8")
    return work

def test_import_preserves_parent_and_is_idempotent(tmp_path,monkeypatch):
    repo,pid,parent=setup_parent(tmp_path)
    work=setup_receipt(tmp_path,repo,parent)
    original=repo.store.read_bytes(f"projects/{pid}/runs/{parent.analysis_id}.json")
    called=[]
    def build(request,plan,data,store,*,mode):
        called.append(request)
        assert mode=="demo" and data==fixture_bytes()
        return fake_result(request.analysis_id,plan)
    monkeypatch.setattr(importer,"build_and_publish",build)
    child=importer.import_revision(repo,pid,parent.analysis_id,work)
    assert child.lineage.source=="lens_import" and child.parent_analysis_id==parent.analysis_id
    assert child.result.plan.quality_focus=="A" and child.result.data_sha256==parent.result.data_sha256
    assert repo.store.read_bytes(f"projects/{pid}/runs/{parent.analysis_id}.json")==original
    assert repo.store.read_bytes(f"workspaces/{child.analysis_id}/lens_receipt.json")== (work/"revision.json").read_bytes()
    assert importer.import_revision(repo,pid,parent.analysis_id,work)==child
    assert len(called)==1 and len(repo.detail(pid).runs)==2

def test_invalid_receipt_does_not_publish(tmp_path,monkeypatch):
    repo,pid,parent=setup_parent(tmp_path)
    work=setup_receipt(tmp_path,repo,parent)
    def forbidden(*args,**kwargs):raise AssertionError("No publication")
    monkeypatch.setattr(importer,"build_and_publish",forbidden)
    record=json.loads((work/"revision.json").read_bytes())
    record["receipt"]["resolved"]=3
    (work/"revision.json").write_text(json.dumps(record),encoding="utf-8")
    with pytest.raises(ValueError,match="completion receipt"):importer.import_revision(repo,pid,parent.analysis_id,work)
    assert len(repo.detail(pid).runs)==1

def test_template_approval_version_and_compatibility(tmp_path,monkeypatch):
    repo,pid,parent=setup_parent(tmp_path)
    plan=AnalysisPlan(kind="measurement_research",quality_focus="B")
    source=repo.record_run(pid,ProjectRunRequest(prompt="fixed revision",parent_analysis_id=parent.analysis_id),
        fake_result(uuid4(),plan),lineage=RevisionLineage(source="lens_import",lens_request_id="test",receipt_sha256="a"*64))
    t=TemplateLibrary(repo)
    with pytest.raises(ValueError,match="not a current"):t.create(pid,TemplateCreate(title="No",source_analysis_id=parent.analysis_id))
    draft=t.create(pid,TemplateCreate(title="Quality",source_analysis_id=source.analysis_id))
    tid=draft.version.template_id
    assert draft.approval is None
    with pytest.raises(ValueError,match="approved"):t.executable(pid,tid)
    approval=t.approve(pid,tid,ApproveRequest(reviewed=True,note="Reviewed"))
    assert approval.approval and t.executable(pid,tid)==draft.version
    with pytest.raises(FileExistsError):t.approve(pid,tid,ApproveRequest(reviewed=True,note="Again"))
    new=t.create(pid,TemplateCreate(title="Quality",source_analysis_id=source.analysis_id,supersedes=tid))
    assert new.version.template_id!=tid and new.version.supersedes==tid and new.approval is None
    assert t.entry(pid,tid).approval==approval.approval
    other=repo.create("Other").project_id
    with pytest.raises(FileNotFoundError):t.version(other,tid)
    monkeypatch.setattr("shared.template_library.recipe_digest",lambda:"0"*64)
    assert not t.entry(pid,tid).compatible
    with pytest.raises(ValueError,match="compatible"):t.executable(pid,tid)

def test_template_runtime_bypasses_planner_and_checks_recipe(tmp_path,monkeypatch):
    repo,pid,parent=setup_parent(tmp_path)
    req=RunRequest(analysis_id=uuid4(),prompt="Approved",parent_analysis_id=parent.analysis_id,
        expected_data_sha256=parent.result.data_sha256,quality_focus="C",expected_recipe_sha256=recipe_digest())
    async def forbidden(*a):raise AssertionError("Unexpected LLM")
    monkeypatch.setattr(exporter,"plan",forbidden)
    def build(request,selected,data,store,*,mode):
        assert selected.quality_focus=="C" and data==fixture_bytes() and mode=="demo"
        return fake_result(request.analysis_id,selected)
    monkeypatch.setattr(exporter,"build_and_publish",build)
    assert asyncio.run(exporter.run_analysis(req,repo.store)).plan.quality_focus=="C"
    with pytest.raises(ValueError,match="Recipe version changed"):
        asyncio.run(exporter.run_analysis(req.model_copy(update={"expected_recipe_sha256":"0"*64}),repo.store))
    with pytest.raises(ValidationError):
        RunRequest(analysis_id=uuid4(),prompt="test",quality_focus="A",expected_recipe_sha256=recipe_digest())

def test_template_api_approval_and_lineage(tmp_path,monkeypatch):
    repo,pid,parent=setup_parent(tmp_path)
    source=repo.record_run(pid,ProjectRunRequest(prompt="fixed",parent_analysis_id=parent.analysis_id),
        fake_result(uuid4(),AnalysisPlan(kind="measurement_research",quality_focus="A")),
        lineage=RevisionLineage(source="lens_import",lens_request_id="test",receipt_sha256="a"*64))
    calls=[]
    async def runtime(req):
        calls.append(req)
        return fake_result(req.analysis_id,AnalysisPlan(kind="measurement_research",quality_focus=req.quality_focus))
    monkeypatch.setattr(bff,"_execute_run",runtime)
    bff.app.dependency_overrides[library]=lambda:repo
    try:
        c=TestClient(bff.app);path=f"/api/projects/{pid}/templates"
        draft=c.post(path,json={"title":"Quality A","source_analysis_id":str(source.analysis_id)})
        assert draft.status_code==201,draft.text
        tid=draft.json()["version"]["template_id"]
        runpath=f"{path}/{tid}/runs";body={"parent_analysis_id":str(parent.analysis_id)}
        assert c.post(runpath,json=body).status_code==409 and not calls
        assert c.post(f"{path}/{tid}/approve",json={"reviewed":False,"note":"No"}).status_code==422
        assert c.post(f"{path}/{tid}/approve",json={"reviewed":True,"note":"Reviewed"}).status_code==200
        result=c.post(runpath,json=body)
        assert result.status_code==201,result.text
        assert result.json()["lineage"]["template_id"]==tid and result.json()["result"]["plan"]["quality_focus"]=="A"
        assert calls[0].expected_data_sha256==parent.result.data_sha256 and calls[0].expected_recipe_sha256==recipe_digest()
        assert len(c.get(f"/api/projects/{pid}").json()["runs"])==3
        assert c.get(path).json()[0]["approval"]
        monkeypatch.setenv("AGENT_RUNTIME_ARN","dummy")
        assert c.get(path).status_code==503
    finally:bff.app.dependency_overrides.pop(library,None)
