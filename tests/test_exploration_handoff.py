from hashlib import sha256
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
import backend.main as bff
from backend.projects import library
from shared.investigation_contracts import ExplorationSpec,EventRequest,canonical_sha256
from shared.investigation_library import InvestigationLibrary,InvestigationConflict
from examples.visual_exploration_engine import calculate
from examples.measurement_fixture import fixture_bytes
from examples.history_fixture import make_history
from examples.investigation_engine import ROOT
from shared.contracts import AnalysisPlan,ProjectRunRequest
from tests.test_iteration import setup,append,approve,run_req,fake_renderer
from tests.test_investigation import request,add_case
from tests.test_template_library import fake_result

@pytest.fixture(autouse=True)
def local(monkeypatch):
    monkeypatch.setenv("FACTORY_EXPLORER","1")
    monkeypatch.setenv("AGENT_MODE","demo")
    monkeypatch.delenv("ARTIFACT_BUCKET",raising=False)
    monkeypatch.delenv("AGENT_RUNTIME_ARN",raising=False)

def action(parent,**updates):
    result=dict(analysis_id=str(parent.analysis_id),data_sha256=parent.result.data_sha256,
        table="quality",question="設備Aの不良率を調査",spec={
          "kind":"bar","x":"equipment","y":"defect_rate","agg":"ratio","split":"",
          "filters":{"day":"2026-12-19","equipment":"A"}})
    result.update(updates)
    return result

def test_exact_exploration_evidence_replay_and_approved_followup(tmp_path):
    repo,pid,parent,lib,iid=setup(tmp_path)
    original=repo.store.read_bytes(f"projects/{pid}/runs/{parent.analysis_id}.json")
    h=append(lib,pid,iid,"hypothesis",statement="設備Aの不良率が悪化",test_plan="p管理図で検証").events[-1]
    cmd=request(1,"attach_exploration",**action(parent,hypothesis_id=str(h.event_id)))
    attached=lib.append(pid,iid,cmd)
    assert lib.append(pid,iid,cmd)==attached
    e=attached.events[-1];ev=e.evidence
    assert ev.method_id=="visual-exploration-recompute-v1"
    assert ev.facts["result"]["overall"]["value"]==100*53/440
    assert ev.facts["result"]["selected"]==1 and ev.facts["source_row_count"]==60
    assert ev.facts["result_sha256"]==canonical_sha256(ev.facts["result"])
    assert ev.facts["spec"]==e.action.spec.model_dump(mode="json")
    p=append(lib,pid,iid,"propose_from_exploration",evidence_id=e.event_id,
             question="設備Aの不良率を比較",hypothesis_id=h.event_id).events[-1]
    assert p.proposal.analysis.method=="quality" and p.proposal.analysis.equipment=="A"
    assert str(e.event_id) in p.proposal.rationale
    assert canonical_sha256(ev.model_dump(mode="json")) in p.proposal.rationale
    with pytest.raises(InvestigationConflict,match="approved"):
        lib.iterate(pid,iid,run_req(lib,pid,iid,p,p),fake_renderer)
    review=approve(lib,pid,iid,p)
    changed=p.proposal.analysis.model_copy(update={"equipment":"B"})
    p2=append(lib,pid,iid,"revise_proposal",proposal_id=p.event_id,
        analysis=changed.model_dump(mode="json"),reason="比較条件を変更").events[-1]
    assert str(e.event_id) in p2.proposal.rationale
    assert canonical_sha256(ev.model_dump(mode="json")) in p2.proposal.rationale
    with pytest.raises(InvestigationConflict,match="approved"):
        lib.iterate(pid,iid,run_req(lib,pid,iid,p2,review),fake_renderer)
    review2=approve(lib,pid,iid,p2)
    done=lib.iterate(pid,iid,run_req(lib,pid,iid,p2,review2),fake_renderer)
    assert done.events[-1].notebook.plan_sha256==p2.proposal.plan_sha256
    assert done.events[-1].evidence.facts["findings"][0]["equipment"]=="B"
    assessment=append(lib,pid,iid,"assessment",hypothesis_id=h.event_id,
        evidence_ids=[e.event_id,done.events[-1].event_id],verdict="inconclusive",reason="追加確認が必要")
    improved=append(lib,pid,iid,"improvement",proposal="検査条件を調べる",target_kpi="不良率",
        evaluation_plan="同じ品番・条件で評価",rationale="原因未確定",evidence_ids=[e.event_id,done.events[-1].event_id])
    assert improved.events[-1].action.evidence_ids[0]==e.event_id
    assert InvestigationLibrary(repo).detail(pid,iid)==improved
    assert repo.store.read_bytes(f"projects/{pid}/runs/{parent.analysis_id}.json")==original

def test_invalid_spec_source_and_tamper_fail_closed(tmp_path,monkeypatch):
    repo,pid,parent,lib,iid=setup(tmp_path)
    for kw in (
        {"data_sha256":"b"*64},
        {"table":"production"},
        {"spec":{"kind":"bar","x":"equipment","y":"defect_rate","agg":"sum"}},
        {"spec":{"kind":"bar","x":"equipment","y":"defect_rate","agg":"ratio","filters":{"unknown":"x"}}},
        {"spec":{"kind":"scatter","x":"defective","y":"defective","agg":""}},
        {"spec":{"kind":"bar","x":"equipment","y":"defect_rate","agg":"ratio","filters":{"equipment":"Z"}}},
    ):
        with pytest.raises(ValueError):
            lib.append(pid,iid,request(0,"attach_exploration",**action(parent,**kw)))
    with pytest.raises(FileNotFoundError):
        lib.append(pid,iid,request(0,"attach_exploration",**action(parent,analysis_id=str(uuid4()))))
    with pytest.raises(ValueError):
        request(0,"attach_exploration",**action(parent,result={"value":999}))
    with pytest.raises(InvestigationConflict,match="Select exploration"):
        lib.append(pid,iid,request(0,"propose_from_exploration",evidence_id=uuid4(),question="不良率を調べて"))
    monkeypatch.delenv("FACTORY_EXPLORER")
    with pytest.raises(InvestigationConflict,match="opt-in"):
        lib.append(pid,iid,request(0,"attach_exploration",**action(parent)))
    monkeypatch.setenv("FACTORY_EXPLORER","1")
    path=repo.store.root/"workspaces"/str(parent.analysis_id)/"measurements.json"
    path.write_bytes(b"changed")
    with pytest.raises(ValueError,match="digest mismatch"):
        lib.append(pid,iid,request(0,"attach_exploration",**action(parent)))
    assert lib.detail(pid,iid).revision==0

def test_server_recompute_all_supported_tables():
    raw=make_history((ROOT/"examples/sample.csv").read_bytes())
    spec=ExplorationSpec(kind="bar",x="product",y="attainment",agg="ratio",split="equipment",filters={"date":"2026-12-19"})
    result,_,_,count=calculate(raw,"production",spec)
    assert count==120 and result["selected"]==8
    assert result["overall"]["value"]==100*1291/1500
    cycle=ExplorationSpec(kind="line",x="day",y="duration_s",agg="p95",filters={"equipment":"B"})
    r,_,_,n=calculate(fixture_bytes(),"cycles",cycle)
    assert n==720 and r["selected"]==180 and len(r["values"])==15
    sensor=ExplorationSpec(kind="scatter",x="temperature_c",y="vibration_mm_s",agg="",split="equipment")
    r,_,_,n=calculate(fixture_bytes(),"sensors",sensor)
    assert n==720 and len(r["values"])==720 and r["missing"]==0
    assert len({v["series"] for v in r["values"]})==4

def test_handoff_http_scope_and_explicit_save(tmp_path,monkeypatch):
    repo,pid,parent,lib,iid=setup(tmp_path)
    path=f"/api/projects/{pid}/investigations/{iid}/events"
    bff.app.dependency_overrides[library]=lambda:repo
    async def forbidden(*args):raise AssertionError("No Runtime")
    monkeypatch.setattr(bff,"_execute_run",forbidden)
    try:
        with TestClient(bff.app,base_url="http://127.0.0.1:8000",client=("127.0.0.1",50000)) as c:
            cmd=request(0,"attach_exploration",**action(parent)).model_dump(mode="json")
            assert c.post(path,json=cmd,headers={"Sec-Fetch-Site":"cross-site"}).status_code==403
            assert c.post(path,json=cmd,headers={"Host":"outside.example"}).status_code==503
            assert lib.detail(pid,iid).revision==0
            saved=c.post(path,json=cmd)
            assert saved.status_code==201,saved.text
            assert saved.json()["events"][0]["evidence"]["facts"]["result"]["overall"]["value"]==100*53/440
            assert c.post(path,json=cmd).json()==saved.json()
    finally:bff.app.dependency_overrides.pop(library,None)


def test_production_exploration_to_pdca_and_reviewed_knowledge(tmp_path):
    from shared.improvement_library import ImprovementLibrary
    from shared.knowledge_library import KnowledgeLibrary
    from tests import test_improvement as imp
    from tests import test_knowledge as know
    repo,pid,parent,iid,_=imp.setup_case(tmp_path)
    inv=InvestigationLibrary(repo)
    e=append(inv,pid,iid,"attach_exploration",**action(parent,table="production",
        question="品番別の未達を探索",spec={"kind":"bar","x":"product","y":"attainment",
        "agg":"ratio","split":"","filters":{"date":"2026-12-19"}})).events[-1]
    assert e.evidence.facts["result"]["overall"]["value"]==100*1291/1500
    mid=append(inv,pid,iid,"improvement",proposal="段取り時間の調査",target_kpi="計画達成率",
        evaluation_plan="同条件の前後比較",rationale="探索の未達を確認したが原因未確定",
        evidence_ids=[e.event_id]).events[-1].event_id
    before=inv.detail(pid,iid)
    lib=ImprovementLibrary(repo)
    p=imp.design(lib,pid,iid,mid,target=93)
    a=imp.approve(lib,pid,iid,mid,p)
    c=imp.compare(lib,pid,iid,mid,p,a)
    t=imp.trial(lib,pid,iid,mid,c)
    o=imp.add(lib,pid,iid,mid,"evaluate",trial_id=t.event_id,synthetic_only=True).events[-1]
    reflection=imp.add(lib,pid,iid,mid,"reflect",outcome_id=o.event_id,decision="revise",
        lesson="目標未達。探索から原因は確定しない",next_check="段取り時間を取得").events[-1]
    knowledge=KnowledgeLibrary(repo)
    draft=know.create(knowledge,pid,iid,mid,reflection.event_id)
    assert draft.source.evidence[0].method_id=="visual-exploration-recompute-v1"
    assert draft.source.executable is False
    assert not draft.source.outcome.target_met
    approved=know.review(knowledge,pid,draft)
    other,target=know.new_target(repo,pid,parent)
    ref=knowledge.attach(other,target,know.reference_request(approved))[0]
    assert ref.record.reference_only and not ref.record.executable
    assert inv.detail(pid,iid)==before
    assert inv.detail(other,target).events==[]
