import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4
from hashlib import sha256
import pytest
from fastapi.testclient import TestClient

import backend.main as bff
from backend.projects import library
from shared.contracts import AnalysisPlan,ProjectRunRequest
from shared.investigation_contracts import InvestigationCreate,EventRequest
from shared.investigation_library import InvestigationLibrary,InvestigationConflict
from shared.improvement_contracts import ImprovementRequest
from shared.improvement_library import ImprovementLibrary
from shared.improvement_state import state_for
from examples.history_fixture import make_history
from examples.investigation_engine import ROOT
from examples import improvement_engine as engine
from tests.test_template_library import setup_parent,fake_result

def setup_case(tmp_path,measurement=False):
    repo,pid,parent=setup_parent(tmp_path)
    if not measurement:
        data=make_history((ROOT/"examples/sample.csv").read_bytes())
        aid=uuid4();plan=AnalysisPlan(kind="research")
        p=tmp_path/"input";p.write_bytes(data);repo.store.put(f"workspaces/{aid}/sample.csv",p)
        p.write_bytes(plan.model_dump_json().encode());repo.store.put(f"workspaces/{aid}/plan.json",p)
        parent=repo.record_run(pid,ProjectRunRequest(prompt="生産実績 Auto Research"),fake_result(aid,plan,sha256(data).hexdigest()))
    inv=InvestigationLibrary(repo)
    detail=inv.create(pid,InvestigationCreate(source_analysis_id=parent.analysis_id,title="改善調査",objective="未達を調査",target_kpi="計画達成率"))
    iid=detail.investigation.investigation_id
    def add(kind,**kw):
        return inv.append(pid,iid,EventRequest(command_id=uuid4(),expected_revision=inv.detail(pid,iid).revision,action={"kind":kind,**kw}))
    action={"question":"データを確認","method":"profile"} if measurement else {"question":"設備別未達","method":"production_summary","dimension":"equipment"}
    evidence=add("analyze",**action).events[-1]
    improvement=add("improvement",proposal="段取り時間の調査と短縮候補",target_kpi="計画達成率",
        evaluation_plan="同じ設備・品番・計画数で比較",evidence_ids=[evidence.event_id],rationale="未達の観測を確認").events[-1]
    return repo,pid,parent,iid,improvement.event_id

def req(rev,kind,**kw):
    return ImprovementRequest(command_id=uuid4(),expected_revision=rev,action={"kind":kind,**kw})

def add(lib,pid,iid,mid,kind,**kw):
    return lib.append(pid,iid,mid,req(lib.detail(pid,iid,mid).revision,kind,**kw))

def design(lib,pid,iid,mid,equipment=None,target=93):
    return add(lib,pid,iid,mid,"design",equipment=equipment,dimension="equipment",recovery_pcts=[25,50,75],
        target_attainment_pct=target,assumptions="行別の正の未達だけを仮定回復。実施効果ではない").events[-1]

def approve(lib,pid,iid,mid,p,decision="approve"):
    return add(lib,pid,iid,mid,"review",plan_id=p.event_id,plan_sha256=p.plan.plan_sha256,decision=decision,reason="条件を確認").events[-1]

def compare(lib,pid,iid,mid,p,a):
    return add(lib,pid,iid,mid,"compare",plan_id=p.event_id,approval_id=a.event_id).events[-1]

def trial(lib,pid,iid,mid,c,pct=50):
    choice=add(lib,pid,iid,mid,"choose",comparison_id=c.event_id,decision="trial",recovery_pct=pct,reason="比較条件の中から選択").events[-1]
    return add(lib,pid,iid,mid,"trial",decision_id=choice.event_id,owner="デモ担当",note="合成データ上の記録",synthetic_only=True).events[-1]

def test_full_pdca_and_immutable_source(tmp_path):
    repo,pid,parent,iid,mid=setup_case(tmp_path)
    inv=InvestigationLibrary(repo);before=inv.detail(pid,iid)
    original=repo.store.read_bytes(f"workspaces/{parent.analysis_id}/sample.csv")
    lib=ImprovementLibrary(repo)
    assert lib.detail(pid,iid,mid).phase=="draft"
    p=design(lib,pid,iid,mid)
    with pytest.raises(ValueError,match="approved"):compare(lib,pid,iid,mid,p,p)
    a=approve(lib,pid,iid,mid,p);c=compare(lib,pid,iid,mid,p,a)
    assert [s.projected for s in c.comparison.scenarios]==[1291,1345,1397,1449]
    assert [s.target_met for s in c.comparison.scenarios]==[False,False,True,True]
    assert c.comparison.scenarios[2].recovered==106
    assert sum(g.projected for g in c.comparison.scenarios[2].groups)==1397
    with pytest.raises(ValueError,match="not compared"):
        add(lib,pid,iid,mid,"choose",comparison_id=c.event_id,decision="trial",recovery_pct=100,reason="未比較")
    t=trial(lib,pid,iid,mid,c)
    run=req(5,"evaluate",trial_id=t.event_id,synthetic_only=True)
    d=lib.append(pid,iid,mid,run);o=d.events[-1].outcome
    assert d.phase=="evaluated" and d.revision==6
    assert (o.baseline_actual,o.projected_actual,o.followup_actual,o.planned)==(1291,1397,1388,1500)
    assert o.actual_difference==97 and o.difference_from_projection==-9 and o.change_pp==6.47
    assert o.followup_attainment_pct==92.53 and not o.target_met
    assert o.baseline_date=="2026-12-19" and o.followup_date=="2026-12-20"
    assert sha256(o.followup_csv.encode()).hexdigest()==o.followup_sha256
    assert o.followup_sha256!=o.source_data_sha256
    assert sum(g.difference for g in o.groups)==97
    assert lib.append(pid,iid,mid,run)==d
    with pytest.raises(ValueError,match="Unmet goal"):
        add(lib,pid,iid,mid,"reflect",outcome_id=d.events[-1].event_id,decision="candidate",lesson="未達",next_check="なし")
    result=add(lib,pid,iid,mid,"reflect",outcome_id=d.events[-1].event_id,decision="revise",lesson="目標未達。効果を断定しない",next_check="段取りと品番構成を確認")
    assert result.phase=="reviewed" and result.revision==7
    assert ImprovementLibrary(repo).detail(pid,iid,mid)==result
    assert inv.detail(pid,iid)==before
    assert repo.store.read_bytes(f"workspaces/{parent.analysis_id}/sample.csv")==original
    p2=design(lib,pid,iid,mid,equipment="A")
    assert p2.plan.supersedes==p.event_id and p2.plan.plan_sha256!=p.plan.plan_sha256
    assert lib.detail(pid,iid,mid).events[:7]==result.events

def test_scope_and_followup_does_not_depend_on_selected_assumption(tmp_path):
    repo,pid,parent,iid,mid=setup_case(tmp_path);lib=ImprovementLibrary(repo)
    p=design(lib,pid,iid,mid,equipment="A",target=80)
    a=approve(lib,pid,iid,mid,p);c=compare(lib,pid,iid,mid,p,a)
    assert [(s.planned,s.baseline,s.projected) for s in c.comparison.scenarios]==[(400,307,307),(400,307,331),(400,307,354),(400,307,377)]
    from examples.investigation_engine import snapshot_context
    ctx,data=snapshot_context(repo,pid,parent.analysis_id)
    low=engine.evaluate(ctx,data,p.plan,c.comparison,25)
    high=engine.evaluate(ctx,data,p.plan,c.comparison,75)
    assert low.followup_sha256==high.followup_sha256
    assert low.followup_actual==high.followup_actual==354
    assert low.projected_actual!=high.projected_actual
    assert low.target_met and high.target_met

def test_revision_and_rejection_require_exact_new_approval(tmp_path):
    repo,pid,parent,iid,mid=setup_case(tmp_path);lib=ImprovementLibrary(repo)
    p=design(lib,pid,iid,mid);a=approve(lib,pid,iid,mid,p)
    p2=design(lib,pid,iid,mid,target=95)
    assert p2.plan.supersedes==p.event_id
    with pytest.raises(ValueError,match="approved"):compare(lib,pid,iid,mid,p,a)
    with pytest.raises(ValueError,match="current plan"):approve(lib,pid,iid,mid,p)
    a2=approve(lib,pid,iid,mid,p2,"reject")
    assert lib.detail(pid,iid,mid).phase=="rejected"
    with pytest.raises(ValueError,match="approved"):compare(lib,pid,iid,mid,p2,a2)
    p3=design(lib,pid,iid,mid);a3=approve(lib,pid,iid,mid,p3);c=compare(lib,pid,iid,mid,p3,a3)
    held=add(lib,pid,iid,mid,"choose",comparison_id=c.event_id,decision="hold",reason="工程制約が未確認")
    assert held.phase=="held"

def test_snapshot_recipe_and_followup_cohort_guards(tmp_path,monkeypatch):
    repo,pid,parent,iid,mid=setup_case(tmp_path);lib=ImprovementLibrary(repo)
    p=design(lib,pid,iid,mid);a=approve(lib,pid,iid,mid,p)
    with monkeypatch.context() as m:
        m.setattr(engine,"recipe_digest",lambda:"0"*64)
        with pytest.raises(ValueError,match="recipe changed"):compare(lib,pid,iid,mid,p,a)
    c=compare(lib,pid,iid,mid,p,a);t=trial(lib,pid,iid,mid,c)
    with monkeypatch.context() as m:
        m.setattr(engine,"followup_bytes",lambda:engine.ROOT.joinpath("examples/improvement_followup.csv").read_text(encoding="utf-8").replace(",220,190",",221,190").encode())
        with pytest.raises(ValueError,match="identical cohort"):add(lib,pid,iid,mid,"evaluate",trial_id=t.event_id,synthetic_only=True)
    assert lib.detail(pid,iid,mid).phase=="trial_recorded"
    (repo.store.root/"workspaces"/str(parent.analysis_id)/"sample.csv").write_bytes(b"changed")
    with pytest.raises(ValueError,match="digest mismatch"):add(lib,pid,iid,mid,"evaluate",trial_id=t.event_id,synthetic_only=True)
    assert lib.detail(pid,iid,mid).revision==5

def test_scope_and_unsupported_measurement(tmp_path):
    repo,pid,parent,iid,mid=setup_case(tmp_path,measurement=True);lib=ImprovementLibrary(repo)
    d=lib.detail(pid,iid,mid)
    assert not d.available and d.unavailable_reason and d.phase=="draft"
    with pytest.raises(InvestigationConflict):design(lib,pid,iid,mid)
    with pytest.raises(FileNotFoundError):lib.detail(pid,iid,uuid4())
    other=repo.create("other").project_id
    with pytest.raises(FileNotFoundError):lib.detail(other,iid,mid)

def test_concurrency_and_idempotence(tmp_path,monkeypatch):
    repo,pid,parent,iid,mid=setup_case(tmp_path);lib=ImprovementLibrary(repo)
    barrier=Barrier(2);put=repo.store.put_record
    def synced(key,data):
        if "/improvement-events/" in key:barrier.wait(timeout=5)
        return put(key,data)
    request=req(0,"design",recovery_pcts=[25,50],target_attainment_pct=90,assumptions="仮定のみ")
    monkeypatch.setattr(repo.store,"put_record",synced)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:lib.append(pid,iid,mid,request),range(2)))
    assert results[0]==results[1] and results[0].revision==1
    with pytest.raises(InvestigationConflict,match="reused"):lib.append(pid,iid,mid,request.model_copy(update={"expected_revision":1}))
    with pytest.raises(InvestigationConflict,match="refresh"):
        lib.append(pid,iid,mid,req(0,"design",recovery_pcts=[25,50],target_attainment_pct=90,assumptions="古い版"))

def test_api_guards_and_no_runtime(tmp_path,monkeypatch):
    repo,pid,parent,iid,mid=setup_case(tmp_path);bff.app.dependency_overrides[library]=lambda:repo
    async def forbidden(*args):raise AssertionError("No LLM or runtime")
    monkeypatch.setattr(bff,"_execute_run",forbidden)
    path=f"/api/projects/{pid}/investigations/{iid}/improvements/{mid}"
    try:
        with TestClient(bff.app) as c:
            assert c.get(path).json()["phase"]=="draft"
            body=req(0,"design",recovery_pcts=[25,50],target_attainment_pct=93,assumptions="合成データ").model_dump(mode="json")
            response=c.post(path+"/events",json=body);assert response.status_code==201,response.text
            assert c.get(path).json()==response.json()
            bad={**body,"command_id":str(uuid4()),"expected_revision":1,"action":{**body["action"],"recovery_pcts":[50,25],"code":"x"}}
            assert c.post(path+"/events",json=bad).status_code==422
            assert c.post(path+"/events",json={**body,"action":{"kind":"evaluate","trial_id":str(uuid4()),"synthetic_only":False}}).status_code==422
            monkeypatch.setenv("AGENT_RUNTIME_ARN","dummy");assert c.get(path).status_code==503
    finally:bff.app.dependency_overrides.pop(library,None)
