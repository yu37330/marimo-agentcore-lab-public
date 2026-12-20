from datetime import timedelta
from hashlib import sha256
from uuid import uuid4
import asyncio
import json

import pytest
from pydantic import ValidationError
from fastapi.testclient import TestClient

from examples.measurement_fixture import make_measurements,fixture_bytes
from examples.measurement_contracts import MeasurementBundle
from examples.measurement_engine import research_measurements,quality_result,sensor_result
from agentcore import exporter
from shared.contracts import AnalysisPlan,AnalysisResult,RunRequest
from shared.storage import Store
from shared.project_library import ProjectLibrary
from backend.projects import library
import backend.main as bff

def encode(bundle):
    return bundle.model_dump_json().encode()

def result_for(report,method,group):
    return next(r for r in report["breakdown"] if r["method"]==method and r["equipment"]==group)

def test_fixture_and_distinct_grains():
    data=fixture_bytes()
    assert data==fixture_bytes()
    bundle=MeasurementBundle.model_validate_json(data)
    assert len(bundle.quality)==60 and len(bundle.cycles)==len(bundle.sensors)==720
    r=research_measurements(data)
    assert r["method_count"]==3 and r["candidate_count"]==3 and r["not_evaluable_count"]==0
    assert {(f["method"],f["equipment"]) for f in r["investigations"]}=={
        ("quality-p-chart-v1","A"),("cycle-tail-v1","B"),("sensor-pca-spe-v1","C")}
    assert len(r["quality_trend"])==60
    quality=result_for(r,"quality-p-chart-v1","A")
    assert quality["current_defective"]==53 and quality["current_inspected"]==440
    assert quality["current_value"]==pytest.approx(100*53/440,abs=1e-6)
    assert result_for(r,"cycle-tail-v1","B")["tail_pct"]==100
    assert result_for(r,"sensor-pca-spe-v1","C")["tail_pct"]==100

@pytest.mark.parametrize("mutation",["future","duplicate","bad_counts","unknown_equipment","nan","negative","string_number","extra"])
def test_contract_rejects_invalid_records(mutation):
    bundle=make_measurements().model_dump(mode="json")
    if mutation=="future":bundle["quality"][0]["day"]="2026-12-20"
    if mutation=="duplicate":bundle["cycles"].append(bundle["cycles"][0].copy())
    if mutation=="bad_counts":bundle["quality"][0]["defective"]=10000
    if mutation=="unknown_equipment":bundle["sensors"][0]["equipment"]="UNKNOWN"
    if mutation=="nan":bundle["sensors"][0]["current_a"]=float("nan")
    if mutation=="negative":bundle["cycles"][0]["duration_s"]=-1
    if mutation=="string_number":bundle["cycles"][0]["duration_s"]="10"
    if mutation=="extra":bundle["quality"][0]["unit"]="not registered"
    with pytest.raises(ValidationError):
        MeasurementBundle.model_validate(bundle)

def test_absent_source_and_zero_inspections():
    bundle=make_measurements()
    bundle.cycles=[]
    bundle.sensors=[]
    bundle.quality=[p.model_copy(update={"inspected":0,"defective":0}) if p.equipment=="A" and p.day==bundle.as_of else p for p in bundle.quality]
    r=research_measurements(encode(bundle))
    assert r["method_count"]==1 and r["candidate_count"]==0
    assert r["not_evaluable_count"]==9
    assert result_for(r,"quality-p-chart-v1","A")["status"]=="not_evaluable"

def test_pca_missingness_and_constant_feature():
    bundle=make_measurements()
    bundle.sensors=[p.model_copy(update={"temperature_c":None}) if p.equipment=="C" and p.day==bundle.as_of else p for p in bundle.sensors]
    bundle.sensors=[p.model_copy(update={"temperature_c":60.0}) if p.equipment=="D" else p for p in bundle.sensors]
    r=research_measurements(encode(bundle))
    assert result_for(r,"sensor-pca-spe-v1","C")["status"]=="not_evaluable"
    assert result_for(r,"sensor-pca-spe-v1","C")["valid_current"]==0
    assert result_for(r,"sensor-pca-spe-v1","D")["status"]=="not_evaluable"
    assert result_for(r,"sensor-pca-spe-v1","D")["limit"] is None

def test_target_does_not_change_historical_statistics():
    bundle=make_measurements()
    first=research_measurements(encode(bundle))
    bundle.quality=[p.model_copy(update={"defective":0}) if p.day==bundle.as_of else p for p in bundle.quality]
    bundle.cycles=[p.model_copy(update={"duration_s":50.0}) if p.day==bundle.as_of else p for p in bundle.cycles]
    bundle.sensors=[p.model_copy(update={"vibration_mm_s":100.0}) if p.day==bundle.as_of else p for p in bundle.sensors]
    second=research_measurements(encode(bundle))
    for before,after in zip(first["breakdown"],second["breakdown"]):
        assert before["baseline_value"]==after["baseline_value"]
        assert before["limit"]==after["limit"]

def test_short_history_skips_all_methods():
    bundle=make_measurements()
    for field in ("quality","cycles","sensors"):
        setattr(bundle,field,[r for r in getattr(bundle,field) if r.day>=bundle.as_of-timedelta(days=2)])
    report=research_measurements(encode(bundle))
    assert report["method_count"]==0 and report["not_evaluable_count"]==12 and report["investigations"]==[]

def test_snapshot_branch_exact_bytes_and_no_model(tmp_path,monkeypatch):
    store=Store(root=tmp_path/"store")
    payload=RunRequest(analysis_id=uuid4(),prompt="測定データのAuto Research",dataset="measurements")
    data,previous=exporter.load_inputs(payload,store)
    assert data==fixture_bytes() and previous is None
    async def forbidden(*args):
        raise AssertionError("Unexpected model call")
    monkeypatch.setattr(exporter,"plan",forbidden)
    def fake_build(request,selected,data,store,*,mode=None):
        assert mode=="demo" and selected.kind=="measurement_research"
        return AnalysisResult(analysis_id=request.analysis_id,summary="test",mode=mode,plan=selected,
            artifacts={k:f"/artifacts/{request.analysis_id}/{k}/index.html" for k in ("dashboard","report","slides")},
            data_sha256=sha256(data).hexdigest())
    monkeypatch.setattr(exporter,"build_and_publish",fake_build)
    initial=asyncio.run(exporter.run_analysis(payload,store))
    p=tmp_path/"snapshot"
    p.write_bytes(data)
    store.put(f"workspaces/{payload.analysis_id}/measurements.json",p)
    p.write_text(initial.plan.model_dump_json(),encoding="utf-8")
    store.put(f"workspaces/{payload.analysis_id}/plan.json",p)
    child=RunRequest(analysis_id=uuid4(),prompt="測定データを再分析",parent_analysis_id=payload.analysis_id,expected_data_sha256=initial.data_sha256)
    assert asyncio.run(exporter.run_analysis(child,store)).data_sha256==initial.data_sha256
    with pytest.raises(ValueError,match="fixed Auto Research"):
        asyncio.run(exporter.run_analysis(child.model_copy(update={"prompt":"別のデータを生成"}),store))
    with pytest.raises(ValueError,match="digest"):
        exporter.load_inputs(child.model_copy(update={"expected_data_sha256":"0"*64}),store)
    with pytest.raises(ValidationError,match="Cannot change dataset"):
        RunRequest(analysis_id=uuid4(),prompt="test",dataset="measurements",parent_analysis_id=payload.analysis_id,expected_data_sha256=initial.data_sha256)

def test_measurement_aws_guard(tmp_path,monkeypatch):
    store=Store(root=tmp_path)
    monkeypatch.setenv("AGENT_RUNTIME_ARN","example")
    with pytest.raises(ValueError,match="local synthetic-only"):
        exporter.load_inputs(RunRequest(analysis_id=uuid4(),prompt="測定データのAuto Research",dataset="measurements"),store)

def test_project_api_forwards_dataset_and_preserves_branch(tmp_path,monkeypatch):
    store=Store(root=tmp_path/"store")
    repo=ProjectLibrary(store)
    calls=[]
    async def runtime(payload):
        calls.append(payload)
        return AnalysisResult(analysis_id=payload.analysis_id,mode="demo",summary="fixture",
            plan=AnalysisPlan(kind="measurement_research"),data_sha256=sha256(fixture_bytes()).hexdigest(),
            artifacts={k:f"/artifacts/{payload.analysis_id}/{k}/index.html" for k in ("dashboard","report","slides")})
    monkeypatch.setattr(bff,"_execute_run",runtime)
    bff.app.dependency_overrides[library]=lambda:repo
    try:
        client=TestClient(bff.app)
        root="/api/projects/"+client.post("/api/projects",json={"title":"Measurement test"}).json()["project_id"]
        resp=client.post(root+"/runs",json={"dataset":"measurements","prompt":"測定データのAuto Research"})
        assert resp.status_code==201,resp.text
        first=resp.json()
        assert calls[0].dataset=="measurements" and calls[0].parent_analysis_id is None
        resp=client.post(root+"/runs",json={"parent_analysis_id":first["analysis_id"],"prompt":"測定データを再分析"})
        assert resp.status_code==201,resp.text
        assert calls[1].dataset is None and calls[1].expected_data_sha256==first["result"]["data_sha256"]
        assert len(client.get(root).json()["runs"])==2
        assert client.post(root+"/runs",json={"parent_analysis_id":first["analysis_id"],"dataset":"measurements","prompt":"test"}).status_code==422
        monkeypatch.setenv("AGENT_RUNTIME_ARN","example")
        assert client.post(root+"/runs",json={"dataset":"measurements","prompt":"測定データのAuto Research"}).status_code==503
        assert len(calls)==2
    finally:
        bff.app.dependency_overrides.pop(library,None)
