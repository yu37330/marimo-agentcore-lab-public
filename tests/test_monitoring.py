from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from threading import Event
from uuid import uuid4
import csv
import io
import pytest
from fastapi.testclient import TestClient
from agentcore import monitoring
from backend.main import app
from backend.monitoring import monitor_store
from examples.detector_catalog import DEFAULT_DETECTOR, PERSISTENT_DETECTOR, scan_detector, investigate, evaluate
from examples.mock_simulator import load_history_rows
from agentcore.planner import demo_plan
from shared.contracts import AnalysisPlan,AnalysisResult
from shared.monitoring_contracts import MonitorRequest
from shared.storage import Store

DATA=monitoring.demo_source()

def req(day="2026-12-19",detector=DEFAULT_DETECTOR,render=True):
    return MonitorRequest(as_of=date.fromisoformat(day),detector_id=detector,dimension="equipment",render_on_alert=render)

def forbidden(*args):
    raise AssertionError("Unexpected investigation or rendering")

def fake_render(data,request,check_id,store):
    from hashlib import sha256
    return AnalysisResult(analysis_id=check_id,summary="mocked export",mode="demo",
        plan=AnalysisPlan(kind="anomaly",dimension=request.dimension,anomaly_detector=request.detector_id),
        artifacts={k:f"/artifacts/{check_id}/{k}/index.html" for k in ("dashboard","report","slides")},
        data_sha256=sha256(data).hexdigest())

def test_catalog_and_scan_only():
    assert len(monitoring.catalog_info()["detectors"])==3
    r=scan_detector(DATA,"equipment",DEFAULT_DETECTOR)
    assert r["candidate_count"]==2 and r["drill_down"]==[] and r["investigation_status"]=="pending"
    r=evaluate(DATA,"equipment",DEFAULT_DETECTOR)
    assert r["investigation_status"]=="mock_completed" and r["focus"]["group"]=="A"
    assert sum(g["positive_gap"] for g in r["drill_down"] if g["dimension"]=="product")==93

def test_alert_only_gate_and_idempotency(tmp_path):
    store=Store(root=tmp_path); calls=[]
    def investigation(data,report):
        calls.append("investigate")
        return investigate(data,report)
    def renderer(*args):
        calls.append("render")
        return fake_render(*args)
    alert=monitoring.check_once(req(),store,renderer=renderer,investigator=investigation)
    assert alert.status=="alert" and alert.investigated and alert.result and alert.llm_calls==0
    again=monitoring.check_once(req(),store,renderer=forbidden,investigator=forbidden)
    assert again==alert and calls==["investigate","render"]
    assert monitoring.history(store)==[alert]

@pytest.mark.parametrize("day,expected",[("2026-12-18","no_candidate"),("2026-12-05","data_insufficient")])
def test_no_candidate_or_insufficient_never_investigate(tmp_path,day,expected):
    r=monitoring.check_once(req(day),Store(root=tmp_path),renderer=forbidden,investigator=forbidden)
    assert r.status==expected and not r.investigated and r.result is None and r.llm_calls==0

def test_consecutive_rejects_one_day_spike():
    r=scan_detector(DATA,"equipment",PERSISTENT_DETECTOR)
    assert r["candidate_count"]==0 and r["not_evaluable_count"]==0
    a=next(g for g in r["breakdown"] if g["group"]=="A")
    assert a["confirmation_days"]==1 and a["status"]=="within_rule"

def test_consecutive_detects_three_days_and_no_lookahead():
    rows=load_history_rows(DATA)
    for row in rows:
        if row["equipment"]=="A" and row["date"]>="2026-12-17":
            row["actual"]=row["plan"]//2
    stream=io.StringIO()
    writer=csv.DictWriter(stream,fieldnames=["date","equipment","product","lane","plan","actual"],lineterminator="\n")
    writer.writeheader();writer.writerows(rows)
    data=stream.getvalue().encode()
    result=evaluate(data,"equipment",PERSISTENT_DETECTOR)
    assert result["focus"]["group"]=="A" and result["focus"]["confirmation_days"]==3
    assert result["candidate_count"]==1
    earlier=monitoring.snapshot_at(data,"2026-12-18")
    assert scan_detector(earlier,"equipment",PERSISTENT_DETECTOR)["candidate_count"]==0
    assert all(r["date"]<="2026-12-18" for r in load_history_rows(earlier))

def test_consecutive_missing_day_is_not_evaluable():
    rows=[r for r in load_history_rows(DATA) if not (r["date"]=="2026-12-18" and r["equipment"]=="A")]
    s=io.StringIO();w=csv.DictWriter(s,fieldnames=["date","equipment","product","lane","plan","actual"],lineterminator="\n");w.writeheader();w.writerows(rows)
    result=scan_detector(s.getvalue().encode(),"equipment",PERSISTENT_DETECTOR)
    assert next(g for g in result["breakdown"] if g["group"]=="A")["status"]=="not_evaluable"

def test_concurrent_claim_does_not_double_start(tmp_path):
    store=Store(root=tmp_path)
    entered=Event();release=Event()
    def renderer(*args):
        entered.set()
        assert release.wait(10)
        return fake_render(*args)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first=pool.submit(monitoring.check_once,req(),store,renderer=renderer)
        try:
            assert entered.wait(10)
            concurrent=monitoring.check_once(req(),store,renderer=forbidden,investigator=forbidden)
            assert concurrent.status=="running"
        finally:
            release.set()
        assert first.result(timeout=10).status=="alert"

def test_render_failure_recorded_without_retry(tmp_path):
    store=Store(root=tmp_path)
    def fail(*args):raise RuntimeError("test failure")
    result=monitoring.check_once(req(),store,renderer=fail)
    assert result.status=="failed" and result.investigated and result.report and result.result is None
    assert monitoring.check_once(req(),store,renderer=forbidden,investigator=forbidden)==result

def test_bad_date_rejected_and_no_history(tmp_path):
    store=Store(root=tmp_path)
    with pytest.raises(ValueError):
        monitoring.check_once(req("2026-12-20"),store)
    assert monitoring.history(store)==[]

def test_monitor_api_and_aws_disabled(tmp_path,monkeypatch):
    store=Store(root=tmp_path)
    app.dependency_overrides[monitor_store]=lambda:store
    try:
        with TestClient(app) as client:
            assert client.get("/api/monitoring/catalog").status_code==200
            body=req(render=False).model_dump(mode="json")
            record=client.post("/api/monitoring/checks",json=body)
            assert record.status_code==200 and record.json()["status"]=="alert"
            assert client.get("/api/monitoring/checks").json()[0]["check_id"]==record.json()["check_id"]
            assert client.post("/api/monitoring/checks",json={**body,"detector_id":"unknown"}).status_code==422
    finally:
        app.dependency_overrides.pop(monitor_store,None)
    monkeypatch.setenv("AGENT_RUNTIME_ARN","dummy")
    assert TestClient(app).get("/api/monitoring/catalog").status_code==503

def test_plan_catalog_selection():
    p=demo_plan("設備別に3日連続の異常検知して")
    assert p.anomaly_detector==PERSISTENT_DETECTOR
    assert demo_plan("品番別に深掘り",p).anomaly_detector==PERSISTENT_DETECTOR
    assert demo_plan("設備別の日次異常検知",p).anomaly_detector is None
