from hashlib import sha256
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
import backend.main as bff
from backend.projects import library
from shared.investigation_contracts import InvestigationCreate,EventRequest
from shared.investigation_library import InvestigationLibrary,InvestigationConflict
from shared.knowledge_contracts import CreateCase,DraftContent,ChangeRequest,ReferenceRequest
from shared.knowledge_library import KnowledgeLibrary
from shared.improvement_library import ImprovementLibrary
from shared.contracts import ProjectRunRequest
from tests.test_improvement import setup_case,design,approve,compare,trial,add
from tests.test_template_library import setup_parent,fake_result

def completed(tmp_path,target=93,with_hypothesis=False):
    repo,pid,parent,iid,mid=setup_case(tmp_path)
    inv=InvestigationLibrary(repo)
    if with_hypothesis:
        def event(kind,**kw):
            return inv.append(pid,iid,EventRequest(command_id=uuid4(),expected_revision=inv.detail(pid,iid).revision,action={"kind":kind,**kw})).events[-1]
        h=event("hypothesis",statement="段取り増加が原因の可能性",test_plan="停止時間と品番構成を取得")
        e=event("analyze",question="生産未達を確認",method="production_summary",dimension="equipment",hypothesis_id=h.event_id)
        event("assessment",hypothesis_id=h.event_id,evidence_ids=[e.event_id],verdict="inconclusive",reason="段取り時間がなく判定不能")
        mid=event("improvement",proposal="段取り条件を調査",target_kpi="計画達成率",evaluation_plan="同一条件で前後比較",evidence_ids=[e.event_id],rationale="未達の根拠はあるが原因未特定").event_id
    lib=ImprovementLibrary(repo)
    p=design(lib,pid,iid,mid,target=target);a=approve(lib,pid,iid,mid,p);c=compare(lib,pid,iid,mid,p,a);t=trial(lib,pid,iid,mid,c)
    o=add(lib,pid,iid,mid,"evaluate",trial_id=t.event_id,synthetic_only=True).events[-1]
    reflection=add(lib,pid,iid,mid,"reflect",outcome_id=o.event_id,decision="revise" if target==93 else "candidate",
        lesson="仮定値と合成観測を区別。段取り要因は未確認",next_check="品番構成と段取り時間を取得").events[-1]
    return repo,pid,parent,iid,mid,reflection.event_id

def content(title="段取りと未達の調査事例"):
    return DraftContent(title=title,tags=["未達","段取り"],guidance="計画達成率を比較し、不足データを確認する",applicability="同一設備・品番・計画数。実効果は未検証")

def create(lib,pid,iid,mid,rid):
    return lib.create(pid,iid,mid,CreateCase(command_id=uuid4(),reflection_id=rid,content=content()))

def change(lib,pid,d,action):
    return lib.change(pid,d.case_id,ChangeRequest(command_id=uuid4(),expected_revision=d.revision,action=action))

def review(lib,pid,d,decision="approve"):
    return change(lib,pid,d,{"kind":"review","version_id":d.current_version.version_id,"version_sha256":d.current_version.version_sha256,
        "decision":decision,"reason":"根拠と合成データの限界を確認","synthetic_acknowledged":True})

def new_target(repo,pid,parent):
    other=repo.create("横展開先").project_id
    repo.record_run(other,ProjectRunRequest(prompt="同じ合成データの別調査"),parent.result)
    d=InvestigationLibrary(repo).create(other,InvestigationCreate(source_analysis_id=parent.analysis_id,
        title="別の工程調査",objective="過去の教訓を参考に独立検証",target_kpi="計画達成率"))
    return other,d.investigation.investigation_id

def reference_request(d):
    return ReferenceRequest(command_id=uuid4(),case_id=d.case_id,version_id=d.current_version.version_id,
        version_sha256=d.current_version.version_sha256,reason="同じ粒度で確認する手順を参考にする",synthetic_acknowledged=True)

def test_pin_historical_source_and_failure_lesson(tmp_path):
    repo,pid,parent,iid,mid,rid=completed(tmp_path,with_hypothesis=True)
    pdca=ImprovementLibrary(repo)
    before=pdca.detail(pid,iid,mid)
    # さらに次の計画を作っても前サイクルの事実が変わらない。
    design(pdca,pid,iid,mid,target=96)
    lib=KnowledgeLibrary(repo)
    with pytest.raises(FileNotFoundError):create(lib,pid,iid,mid,uuid4())
    request=CreateCase(command_id=uuid4(),reflection_id=rid,content=content())
    d=lib.create(pid,iid,mid,request)
    assert d.status=="draft" and d.revision==1
    assert d.source.reflection_id==rid and d.source.reflection_revision==7
    assert d.source.outcome.target_met is False
    assert (d.source.outcome.baseline_actual,d.source.outcome.projected_actual,d.source.outcome.followup_actual)==(1291,1397,1388)
    assert d.source.plan.design.target_attainment_pct==93
    assert d.source.hypotheses[0].assessment.verdict=="inconclusive"
    assert d.source.evidence[0].method_id=="investigation-production-summary-v1"
    assert d.source.executable is False and d.source.synthetic_only is True
    assert lib.create(pid,iid,mid,request)==d
    with pytest.raises(InvestigationConflict,match="already registered"):create(lib,pid,iid,mid,rid)
    assert lib.search(pid,"未達")==[]
    assert lib.search(pid,"段取り",scope="own")[0].status=="draft"
    a=review(lib,pid,d)
    assert a.status=="approved" and a.approval_id
    assert lib.search(pid,"段取り 目標未達")[0].case_id==a.case_id
    assert lib.search(pid,"nonexistent")==[]
    assert pdca.detail(pid,iid,mid).events[:7]==before.events

def test_cross_project_reuse_revision_and_withdrawal(tmp_path):
    repo,pid,parent,iid,mid,rid=completed(tmp_path)
    lib=KnowledgeLibrary(repo);d=create(lib,pid,iid,mid,rid)
    other,target=new_target(repo,pid,parent)
    initial=InvestigationLibrary(repo).detail(other,target)
    with pytest.raises(FileNotFoundError):lib.for_project(other,d.case_id)
    with pytest.raises(FileNotFoundError):lib.attach(other,target,reference_request(d))
    a=review(lib,pid,d);req=reference_request(a)
    assert lib.search(other,"段取り")[0].case_id==a.case_id
    assert lib.search(other,scope="own")==[]
    refs=lib.attach(other,target,req);r=refs[0].record
    assert refs[0].current_approval and r.reference_only and not r.executable
    assert r.target_data_sha256==initial.investigation.dataset.data_sha256
    assert lib.attach(other,target,req)==refs
    with pytest.raises(InvestigationConflict,match="already referenced"):lib.attach(other,target,reference_request(a))
    with pytest.raises(FileNotFoundError):review(lib,other,d)
    assert InvestigationLibrary(repo).detail(other,target)==initial
    d2=change(lib,pid,a,{"kind":"revise","content":content("次の版").model_dump(mode="json")})
    assert d2.status=="draft" and d2.approval_id is None and d2.current_version.supersedes==a.current_version.version_id
    assert lib.search(other)==[]
    assert not lib.references(other,target)[0].current_approval
    with pytest.raises(FileNotFoundError):lib.attach(other,target,reference_request(d2))
    with pytest.raises(ValueError,match="current version"):
        change(lib,pid,d2,{"kind":"review","version_id":a.current_version.version_id,"version_sha256":a.current_version.version_sha256,
            "decision":"approve","reason":"旧版","synthetic_acknowledged":True})
    a2=review(lib,pid,d2)
    shared=lib.for_project(other,a2.case_id)
    assert len(shared.events)==2 and shared.current_version.content.title=="次の版"
    assert len(lib.attach(other,target,reference_request(a2)))==2
    w=review(lib,pid,a2,"withdraw")
    assert w.status=="withdrawn" and not lib.search(other)
    assert all(not x.current_approval for x in lib.references(other,target))
    assert lib.references(other,target)[0].record==r

def test_source_change_rejected_and_version_review_exact(tmp_path):
    repo,pid,parent,iid,mid,rid=completed(tmp_path,target=92)
    lib=KnowledgeLibrary(repo);d=create(lib,pid,iid,mid,rid)
    assert d.source.outcome.target_met is True
    bad=ChangeRequest(command_id=uuid4(),expected_revision=d.revision,action={"kind":"review","version_id":d.current_version.version_id,
        "version_sha256":"0"*64,"decision":"approve","reason":"誤った版","synthetic_acknowledged":True})
    with pytest.raises(ValueError,match="current version"):lib.change(pid,d.case_id,bad)
    r=review(lib,pid,d,"reject")
    assert r.status=="rejected" and not lib.search(pid)
    with pytest.raises(ValueError,match="draft"):review(lib,pid,r)
    d2=change(lib,pid,r,{"kind":"revise","content":content().model_dump(mode="json")})
    (repo.store.root/"workspaces"/str(parent.analysis_id)/"sample.csv").write_bytes(b"changed")
    with pytest.raises(ValueError,match="digest mismatch"):review(lib,pid,d2)
    assert lib.detail(d.case_id)==d2

def test_api_scope_guards_and_reference_not_evidence(tmp_path,monkeypatch):
    repo,pid,parent,iid,mid,rid=completed(tmp_path)
    other,target=new_target(repo,pid,parent)
    bff.app.dependency_overrides[library]=lambda:repo
    async def forbidden(*args):raise AssertionError("No runtime or LLM")
    monkeypatch.setattr(bff,"_execute_run",forbidden)
    try:
        with TestClient(bff.app) as c:
            source=f"/api/projects/{pid}/investigations/{iid}/improvements/{mid}/knowledge"
            req=CreateCase(command_id=uuid4(),reflection_id=rid,content=content())
            response=c.post(source,json=req.model_dump(mode="json"));assert response.status_code==201,response.text
            d=response.json();kid=d["case_id"];v=d["current_version"]
            path=f"/api/projects/{pid}/knowledge/{kid}"
            assert c.get(f"/api/projects/{other}/knowledge").json()==[]
            assert c.get(f"/api/projects/{other}/knowledge/{kid}").status_code==404
            bad={"command_id":str(uuid4()),"expected_revision":1,"action":{"kind":"review","version_id":v["version_id"],"version_sha256":v["version_sha256"],"decision":"approve","reason":"確認","synthetic_acknowledged":False}}
            assert c.post(path+"/events",json=bad).status_code==422
            bad["action"]["synthetic_acknowledged"]=True
            approved=c.post(path+"/events",json=bad);assert approved.status_code==201,approved.text
            assert c.get(f"/api/projects/{other}/knowledge?q=未達").json()[0]["case_id"]==kid
            target_path=f"/api/projects/{other}/investigations/{target}"
            response=c.post(target_path+"/knowledge",json={"command_id":str(uuid4()),"case_id":kid,"version_id":v["version_id"],"version_sha256":v["version_sha256"],"reason":"参考のみ","synthetic_acknowledged":True})
            assert response.status_code==201,response.text
            ref=response.json()[0]["record"]["reference_id"]
            assert c.get(target_path).json()["events"]==[]
            body={"command_id":str(uuid4()),"expected_revision":0,"action":{"kind":"improvement","proposal":"転用","target_kpi":"KPI","evaluation_plan":"検証","rationale":"参考","evidence_ids":[ref]}}
            assert c.post(target_path+"/events",json=body).status_code==409
            monkeypatch.setenv("AGENT_RUNTIME_ARN","dummy")
            assert c.get(f"/api/projects/{pid}/knowledge").status_code==503
    finally:bff.app.dependency_overrides.pop(library,None)

def test_concurrent_commands_and_stale_revision(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    repo,pid,parent,iid,mid,rid=completed(tmp_path)
    lib=KnowledgeLibrary(repo);d=create(lib,pid,iid,mid,rid)
    req=ChangeRequest(command_id=uuid4(),expected_revision=1,action={"kind":"review","version_id":d.current_version.version_id,
        "version_sha256":d.current_version.version_sha256,"decision":"approve","reason":"確認","synthetic_acknowledged":True})
    with ThreadPoolExecutor(max_workers=2) as pool:
        a,b=pool.map(lambda _:lib.change(pid,d.case_id,req),range(2))
    assert a==b and a.revision==2
    with pytest.raises(InvestigationConflict,match="reused"):lib.change(pid,d.case_id,req.model_copy(update={"expected_revision":2}))
    with pytest.raises(InvestigationConflict,match="refresh"):lib.change(pid,d.case_id,req.model_copy(update={"command_id":uuid4()}))
