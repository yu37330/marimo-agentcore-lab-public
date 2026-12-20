import json
from hashlib import sha256
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from fastapi.testclient import TestClient
import pytest

import backend.main as bff
from backend.projects import library
from shared.contracts import AnalysisPlan,ProjectRunRequest
from shared.investigation_contracts import InvestigationCreate,EventRequest
from shared.investigation_library import InvestigationLibrary,InvestigationConflict
from examples.investigation_engine import ROOT
from examples.history_fixture import make_history
from examples.measurement_fixture import fixture_bytes
from tests.test_template_library import setup_parent,fake_result

def add_case(repo,pid,parent):
    return InvestigationLibrary(repo).create(pid,InvestigationCreate(source_analysis_id=parent.analysis_id,
        title="設備品質調査",objective="品質悪化の根拠を確認",target_kpi="不良率"))

def request(rev,kind,**kw):
    return EventRequest(command_id=uuid4(),expected_revision=rev,action={"kind":kind,**kw})

def test_measurement_collaboration_retains_evidence_and_human_decision(tmp_path):
    repo,pid,parent=setup_parent(tmp_path)
    lib=InvestigationLibrary(repo)
    case=add_case(repo,pid,parent)
    iid=case.investigation.investigation_id
    assert case.investigation.dataset.records=={"quality":60,"cycles":720,"sensors":720}
    assert "手直し率・復旧時間" in case.investigation.dataset.unavailable
    original=repo.store.read_bytes(f"projects/{pid}/runs/{parent.analysis_id}.json")
    def add(rev,kind,**kw):
        return lib.append(pid,iid,request(rev,kind,**kw))
    a=add(0,"hypothesis",statement="設備Aの不良率が悪化",test_plan="p管理図の比較")
    hid=a.events[-1].event_id
    a=add(1,"analyze",question="不良率を比較して",method="quality",equipment="A",hypothesis_id=hid)
    eid=a.events[-1].event_id
    ev=a.events[-1].evidence
    assert ev.facts["findings"][0]["current_defective"]==53
    assert ev.facts["findings"][0]["current_inspected"]==440
    assert ev.facts["findings"][0]["status"]=="candidate"
    assert len(ev.facts["quality_trend"])==15 and ev.recipe_sha256
    a=add(2,"analyze",question="サイクルも確認",method="cycle",equipment="A",hypothesis_id=hid)
    assert a.events[-1].evidence.facts["findings"][0]["status"]=="within_rule"
    a=add(3,"assessment",hypothesis_id=hid,evidence_ids=[eid,a.events[-1].event_id],verdict="supports",
        reason="品質の悪化候補。サイクル悪化の証拠はない。原因は未特定")
    assert a.events[-1].assistant is None
    a=add(4,"improvement",proposal="品番別に再検査して検査条件を確認",target_kpi="不良率",
        evaluation_plan="同一品番・条件で比較",evidence_ids=[eid],rationale="不良率上昇を確認したため")
    assert a.revision==5
    # 新しいLibraryインスタンスで復元。再計算は不要。
    restarted=InvestigationLibrary(repo).detail(pid,iid)
    assert restarted==a and restarted.events[1].evidence==ev
    assert repo.store.read_bytes(f"projects/{pid}/runs/{parent.analysis_id}.json")==original
    assert repo.store.read_bytes(f"workspaces/{parent.analysis_id}/measurements.json")==fixture_bytes()

def test_production_analysis_and_mock_improvement(tmp_path):
    repo,pid,parent=setup_parent(tmp_path)
    data=make_history((ROOT/"examples"/"sample.csv").read_bytes())
    aid=uuid4();plan=AnalysisPlan(kind="research")
    p=tmp_path/"payload";p.write_bytes(data);repo.store.put(f"workspaces/{aid}/sample.csv",p)
    p.write_bytes(plan.model_dump_json().encode());repo.store.put(f"workspaces/{aid}/plan.json",p)
    run=repo.record_run(pid,ProjectRunRequest(prompt="生産実績 Auto Research"),fake_result(aid,plan,sha256(data).hexdigest()))
    lib=InvestigationLibrary(repo);case=add_case(repo,pid,run);iid=case.investigation.investigation_id
    assert case.investigation.dataset.records=={"production":120}
    s=lib.append(pid,iid,request(0,"analyze",question="品番別未達",method="production_summary",dimension="product"))
    assert s.events[-1].evidence.facts["planned"]==1500
    assert s.events[-1].evidence.facts["actual"]==1291
    s=lib.append(pid,iid,request(1,"analyze",question="異常を調べる",method="production_research",dimension="equipment"))
    assert s.events[-1].evidence.facts["focus"]["group"]=="A"
    s=lib.append(pid,iid,request(2,"analyze",question="50%回復仮定",method="recovery",dimension="equipment",recovery_pct=50))
    assert s.events[-1].evidence.facts["projected"]==1397
    assert "仮定" in s.events[-1].evidence.limitation
    with pytest.raises(ValueError,match="not available"):
        lib.append(pid,iid,request(3,"analyze",question="品質",method="quality"))
    with pytest.raises(InvestigationConflict,match="another snapshot"):
        lib.append(pid,iid,request(3,"attach_run",analysis_id=parent.analysis_id,question="別データ"))
    assert lib.detail(pid,iid).revision==3

def test_idempotence_stale_revision_and_reference_validation(tmp_path):
    repo,pid,parent=setup_parent(tmp_path)
    lib=InvestigationLibrary(repo);case=add_case(repo,pid,parent);iid=case.investigation.investigation_id
    cmd=request(0,"note",text="現場メモ")
    a=lib.append(pid,iid,cmd)
    assert lib.append(pid,iid,cmd)==a
    with pytest.raises(InvestigationConflict,match="reused"):
        lib.append(pid,iid,cmd.model_copy(update={"expected_revision":1}))
    with pytest.raises(InvestigationConflict,match="refresh"):
        lib.append(pid,iid,request(0,"note",text="古い版"))
    with pytest.raises(InvestigationConflict,match="Hypothesis"):
        lib.append(pid,iid,request(1,"analyze",question="不正ID",method="quality",hypothesis_id=uuid4()))
    with pytest.raises(InvestigationConflict,match="unique evidence"):
        lib.append(pid,iid,request(1,"improvement",proposal="案",target_kpi="KPI",evaluation_plan="評価",rationale="理由",evidence_ids=[uuid4()]))
    assert lib.detail(pid,iid).revision==1

def test_linked_run_and_user_assessment_requires_related_evidence(tmp_path):
    repo,pid,parent=setup_parent(tmp_path)
    lib=InvestigationLibrary(repo);case=add_case(repo,pid,parent);iid=case.investigation.investigation_id
    a=lib.append(pid,iid,request(0,"hypothesis",statement="Aが異常",test_plan="検証"))
    hid=a.events[-1].event_id
    a=lib.append(pid,iid,request(1,"attach_run",analysis_id=parent.analysis_id,question="参考"))
    eid=a.events[-1].event_id
    assert a.events[-1].evidence.kind=="linked_run"
    with pytest.raises(InvestigationConflict,match="Associate evidence"):
        lib.append(pid,iid,request(2,"assessment",hypothesis_id=hid,evidence_ids=[eid],verdict="supports",reason="要検証"))
    a=lib.append(pid,iid,request(2,"assessment",hypothesis_id=hid,evidence_ids=[eid],verdict="inconclusive",reason="未確認"))
    assert a.revision==3
    other=repo.create("Other").project_id
    with pytest.raises(FileNotFoundError):lib.detail(other,iid)

def test_snapshot_change_prevents_analysis_but_saved_history_readable(tmp_path):
    repo,pid,parent=setup_parent(tmp_path)
    lib=InvestigationLibrary(repo);case=add_case(repo,pid,parent);iid=case.investigation.investigation_id
    a=lib.append(pid,iid,request(0,"analyze",question="データ確認",method="profile"))
    p=repo.store.root/"workspaces"/str(parent.analysis_id)/"measurements.json"
    p.write_bytes(b"corrupted")
    with pytest.raises(ValueError,match="digest mismatch"):
        lib.append(pid,iid,request(1,"analyze",question="再計算",method="quality"))
    assert lib.detail(pid,iid)==a

def test_concurrent_writers_do_not_overwrite(tmp_path,monkeypatch):
    repo,pid,parent=setup_parent(tmp_path)
    lib=InvestigationLibrary(repo);case=add_case(repo,pid,parent);iid=case.investigation.investigation_id
    barrier=Barrier(2);put=repo.store.put_record
    def synchronized(key,data):
        if "/investigation-events/" in key:barrier.wait(timeout=5)
        return put(key,data)
    monkeypatch.setattr(repo.store,"put_record",synchronized)
    def append(text):
        try:return lib.append(pid,iid,request(0,"note",text=text)).revision
        except InvestigationConflict:return "conflict"
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes=list(pool.map(append,["一つ目","二つ目"]))
    assert sorted(outcomes,key=str)==[1,"conflict"]
    assert lib.detail(pid,iid).revision==1

def test_api_persistence_and_local_guard(tmp_path,monkeypatch):
    repo,pid,parent=setup_parent(tmp_path)
    bff.app.dependency_overrides[library]=lambda:repo
    async def no_runtime(*args):raise AssertionError("No runtime or LLM")
    monkeypatch.setattr(bff,"_execute_run",no_runtime)
    try:
        with TestClient(bff.app) as c:
            path=f"/api/projects/{pid}/investigations"
            response=c.post(path,json={"source_analysis_id":str(parent.analysis_id),"title":"品質調査","objective":"確認","target_kpi":"不良率"})
            assert response.status_code==201,response.text
            iid=response.json()["investigation"]["investigation_id"]
            assert c.get(path).json()[0]["investigation_id"]==iid
            ep=path+"/"+iid+"/events"
            response=c.post(ep,json=request(0,"analyze",question="品質",method="quality",equipment="A").model_dump(mode="json"))
            assert response.status_code==201,response.text
            assert response.json()["events"][0]["evidence"]["facts"]["findings"][0]["current_defective"]==53
            assert c.get(path+"/"+iid).json()==response.json()
            assert c.post(ep,json={"command_id":str(uuid4()),"expected_revision":1,"action":{"kind":"analyze","question":"x","method":"quality","code":"print(1)"}}).status_code==422
            monkeypatch.setenv("AGENT_RUNTIME_ARN","dummy")
            assert c.get(path).status_code==503
    finally:bff.app.dependency_overrides.pop(library,None)
