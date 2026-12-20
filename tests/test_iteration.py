from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4
from hashlib import sha256
import pytest
from fastapi.testclient import TestClient
import backend.main as bff
from backend.projects import library
from shared.investigation_contracts import EventRequest,IterationRequest,NotebookVersion,canonical_sha256
from shared.investigation_library import InvestigationLibrary,InvestigationConflict
from shared.iteration_state import state_for
from examples.investigation_engine import execute
from tests.test_investigation import add_case,request
from tests.test_template_library import setup_parent

def setup(tmp_path):
    repo,pid,parent=setup_parent(tmp_path)
    lib=InvestigationLibrary(repo);case=add_case(repo,pid,parent)
    return repo,pid,parent,lib,case.investigation.investigation_id

def append(lib,pid,iid,kind,**kwargs):
    return lib.append(pid,iid,request(lib.detail(pid,iid).revision,kind,**kwargs))

def propose(lib,pid,iid,question="設備Aの不良率を比較",hypothesis_id=None):
    return append(lib,pid,iid,"propose",question=question,hypothesis_id=hypothesis_id).events[-1]

def approve(lib,pid,iid,p,decision="approve"):
    return append(lib,pid,iid,"review_proposal",proposal_id=p.event_id,plan_sha256=p.proposal.plan_sha256,decision=decision,reason="条件を確認").events[-1]

def run_req(lib,pid,iid,p,review):
    return IterationRequest(command_id=uuid4(),expected_revision=lib.detail(pid,iid).revision,proposal_id=p.event_id,approval_id=review.event_id)

def fake_renderer(repo,case,proposal,nid,ctx,data):
    evidence=execute(ctx,data,proposal.analysis)
    return evidence,NotebookVersion(notebook_id=nid,parent_notebook_id=proposal.parent_notebook_id,
        data_sha256=ctx.data_sha256,plan_sha256=proposal.plan_sha256,recipe_sha256=proposal.recipe_sha256,
        source_sha256="1"*64,report_sha256=canonical_sha256(evidence.model_dump(mode="json")),
        input_signature="2"*64,dashboard_path=f"/artifacts/{nid}/dashboard/index.html")

def test_proposal_edit_revokes_approval_and_iterates(tmp_path):
    repo,pid,parent,lib,iid=setup(tmp_path)
    before=repo.store.read_bytes(f"projects/{pid}/runs/{parent.analysis_id}.json")
    h=append(lib,pid,iid,"hypothesis",statement="Aの品質が悪化",test_plan="品質管理図").events[-1]
    p=propose(lib,pid,iid,hypothesis_id=h.event_id)
    assert p.proposal.analysis.method=="quality" and p.proposal.analysis.equipment=="A"
    assert p.evidence is None
    with pytest.raises(InvestigationConflict,match="approved"):
        lib.iterate(pid,iid,run_req(lib,pid,iid,p,p),fake_renderer)
    review=approve(lib,pid,iid,p)
    changed=p.proposal.analysis.model_copy(update={"equipment":"B"})
    p2=append(lib,pid,iid,"revise_proposal",proposal_id=p.event_id,analysis=changed.model_dump(mode="json"),reason="Bを先に確認").events[-1]
    assert p2.proposal.supersedes==p.event_id and p2.proposal.plan_sha256!=p.proposal.plan_sha256
    with pytest.raises(InvestigationConflict,match="approved"):
        lib.iterate(pid,iid,run_req(lib,pid,iid,p,review),fake_renderer)
    with pytest.raises(InvestigationConflict,match="current proposal"):
        approve(lib,pid,iid,p)
    review2=approve(lib,pid,iid,p2)
    req=run_req(lib,pid,iid,p2,review2)
    calls=[]
    def render(*args):calls.append(args);return fake_renderer(*args)
    done=lib.iterate(pid,iid,req,render)
    ev=done.events[-1]
    assert ev.action.status=="succeeded" and ev.notebook and ev.evidence
    assert ev.evidence.facts["findings"][0]["equipment"]=="B"
    assert ev.action.hypothesis_id==h.event_id
    assert lib.iterate(pid,iid,req,render)==done and len(calls)==1
    with pytest.raises(InvestigationConflict):lib.iterate(pid,iid,run_req(lib,pid,iid,p2,review2),render)
    p3=propose(lib,pid,iid,"設備Aも確認",h.event_id)
    assert p3.proposal.parent_notebook_id==ev.notebook.notebook_id
    assert p3.proposal.analysis.method=="quality" and p3.proposal.analysis.equipment=="A"
    a3=approve(lib,pid,iid,p3)
    done2=lib.iterate(pid,iid,run_req(lib,pid,iid,p3,a3),render)
    ev2=done2.events[-1]
    assert ev2.notebook.parent_notebook_id==ev.notebook.notebook_id
    assert ev2.evidence.facts["findings"][0]["current_defective"]==53
    assessment=append(lib,pid,iid,"assessment",hypothesis_id=h.event_id,evidence_ids=[ev2.event_id],verdict="supports",reason="候補を確認")
    assert assessment.events[-1].action.verdict=="supports"
    assert InvestigationLibrary(repo).detail(pid,iid)==assessment
    assert repo.store.read_bytes(f"projects/{pid}/runs/{parent.analysis_id}.json")==before

def test_reject_and_missing_data_proposal(tmp_path):
    repo,pid,parent,lib,iid=setup(tmp_path)
    p=propose(lib,pid,iid,"手直し率が悪化している？")
    assert p.proposal.analysis.method=="profile"
    review=approve(lib,pid,iid,p,"reject")
    with pytest.raises(InvestigationConflict):lib.iterate(pid,iid,run_req(lib,pid,iid,p,review),fake_renderer)
    p2=propose(lib,pid,iid,"設備Cのセンサーを比較")
    assert p2.proposal.analysis.method=="sensor" and p2.proposal.analysis.equipment=="C"
    assert state_for(lib.detail(pid,iid).events).status=="pending"
    with pytest.raises(InvestigationConflict):propose(lib,pid,iid)
    wrong=p2.proposal.analysis.model_copy(update={"method":"production_summary","dimension":"equipment","equipment":None})
    with pytest.raises(ValueError,match="not available"):
        append(lib,pid,iid,"revise_proposal",proposal_id=p2.event_id,analysis=wrong.model_dump(mode="json"),reason="違うデータ")
    assert state_for(lib.detail(pid,iid).events).status=="pending"

def test_stale_recipe_snapshot_and_fake_completion_rejected(tmp_path,monkeypatch):
    repo,pid,parent,lib,iid=setup(tmp_path)
    p=propose(lib,pid,iid)
    review=approve(lib,pid,iid,p)
    with monkeypatch.context() as m:
        m.setattr("shared.investigation_library.iteration_recipe_digest",lambda:"0"*64)
        with pytest.raises(InvestigationConflict,match="Recipe changed"):
            lib.iterate(pid,iid,run_req(lib,pid,iid,p,review),fake_renderer)
    assert lib.detail(pid,iid).revision==2
    raw={"command_id":str(uuid4()),"expected_revision":2,"action":{"kind":"iteration_finish","start_id":str(uuid4()),"proposal_id":str(p.event_id),"status":"succeeded","reason":"fake"}}
    with pytest.raises(ValueError):EventRequest.model_validate(raw)
    (repo.store.root/"workspaces"/str(parent.analysis_id)/"measurements.json").write_bytes(b"changed")
    with pytest.raises(ValueError,match="digest mismatch"):lib.iterate(pid,iid,run_req(lib,pid,iid,p,review),fake_renderer)
    assert lib.detail(pid,iid).revision==2

def test_running_claim_concurrent_duplicate_and_failure(tmp_path):
    repo,pid,parent,lib,iid=setup(tmp_path)
    p=propose(lib,pid,iid);review=approve(lib,pid,iid,p)
    req=run_req(lib,pid,iid,p,review)
    entered=Event();release=Event();calls=[]
    def render(*args):
        calls.append(args);entered.set()
        assert release.wait(10)
        raise RuntimeError("intentional failure")
    with ThreadPoolExecutor(max_workers=1) as pool:
        job=pool.submit(lib.iterate,pid,iid,req,render)
        assert entered.wait(10)
        try:
            running=lib.detail(pid,iid)
            assert state_for(running.events).status=="running"
            assert lib.iterate(pid,iid,req,render)==running
            with pytest.raises(InvestigationConflict,match="claimed"):
                append(lib,pid,iid,"note",text="競合")
        finally:release.set()
        done=job.result(timeout=15)
    assert len(calls)==1 and done.events[-1].action.status=="failed"
    assert done.events[-1].evidence is None and done.events[-1].notebook is None
    assert lib.iterate(pid,iid,req,render)==done
    assert propose(lib,pid,iid).proposal.parent_notebook_id is None

def test_iteration_api_guards_and_approval(tmp_path,monkeypatch):
    repo,pid,parent,lib,iid=setup(tmp_path)
    p=propose(lib,pid,iid);review=approve(lib,pid,iid,p)
    req=run_req(lib,pid,iid,p,review).model_dump(mode="json")
    path=f"/api/projects/{pid}/investigations/{iid}/iterations"
    bff.app.dependency_overrides[library]=lambda:repo
    import backend.investigations as routes
    monkeypatch.setattr(routes,"render_iteration",fake_renderer)
    try:
        with TestClient(bff.app) as client:
            assert client.post(path,json=req).status_code==503
            monkeypatch.setattr(routes,"export_available",lambda:True)
            assert client.post(path,json=req).status_code==403
            bff.app.dependency_overrides[routes.iteration_config]=lambda:None
            response=client.post(path,json=req)
            assert response.status_code==201,response.text
            assert response.json()["events"][-1]["action"]["status"]=="succeeded"
    finally:
        bff.app.dependency_overrides.pop(routes.iteration_config,None)
        bff.app.dependency_overrides.pop(library,None)
