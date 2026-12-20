from pathlib import Path
from datetime import date
import csv
import io
import pytest
from examples.history_fixture import make_history
from examples.mock_simulator import load_history_rows
from examples.cusum_detector import CUSUM_ID, scan_cusum
from examples.detector_catalog import DEFAULT_DETECTOR, PERSISTENT_DETECTOR,scan_detector,evaluate
from examples.research_engine import research,profile_data
from agentcore.monitoring import snapshot_at,check_once
from shared.monitoring_contracts import MonitorRequest
from shared.storage import Store
from agentcore.planner import demo_plan
from shared.contracts import AnalysisPlan
from agentcore.quality import verify_exports
from tests.test_prepared_quality import put_manifest

SAMPLE=(Path(__file__).resolve().parents[1]/"examples"/"sample.csv").read_bytes()
DATA=make_history(SAMPLE)

def dump(rows):
    s=io.StringIO()
    w=csv.DictWriter(s,fieldnames=["date","equipment","product","lane","plan","actual"],lineterminator="\n")
    w.writeheader();w.writerows(rows)
    return s.getvalue().encode()

def by_group(result,group):
    return next(r for r in result["breakdown"] if r["group"]==group)

def test_cusum_observed_spike_and_fixed_baseline():
    r=scan_detector(DATA,"equipment",CUSUM_ID)
    assert r["as_of"]=="2026-12-19" and r["monitor_start"]=="2026-12-13"
    a=by_group(r,"A")
    assert a["history_count"]==8 and a["monitor_days"]==7
    assert a["median_pct"]==5 and a["status"]=="candidate"
    assert a["threshold_pct"] is None and a["first_crossing"]=="2026-12-19"
    assert r["drill_down"]==[]
    assert evaluate(DATA,"equipment",CUSUM_ID)["investigation_status"]=="mock_completed"

def test_cusum_gradual_weak_shift_not_daily_mad():
    rows=load_history_rows(DATA)
    for row in rows:
        if row["date"]>="2026-12-13" and row["equipment"]=="A":
            row["actual"]=row["plan"]-(row["plan"]*8+50)//100
    data=dump(rows)
    assert by_group(scan_detector(data,"equipment",DEFAULT_DETECTOR),"A")["status"]=="within_rule"
    assert by_group(scan_detector(data,"equipment",PERSISTENT_DETECTOR),"A")["status"]=="within_rule"
    a=by_group(scan_detector(data,"equipment",CUSUM_ID),"A")
    assert a["status"]=="candidate" and a["score"]>=5
    # 比較期間より前の履歴に監視窓のデータが混入していない。
    assert a["median_pct"]==5

def test_cusum_missing_monitor_day_is_not_evaluable():
    rows=[r for r in load_history_rows(DATA) if not (r["equipment"]=="A" and r["date"]=="2026-12-16")]
    a=by_group(scan_cusum(dump(rows),"equipment"),"A")
    assert a["status"]=="not_evaluable" and a["score"] is None

def test_cusum_undated_and_short_history():
    assert scan_cusum(SAMPLE,"equipment")["not_evaluable_count"]==4
    short=snapshot_at(DATA,"2026-12-12")
    assert scan_cusum(short,"equipment")["not_evaluable_count"]==4

def test_research_selects_and_compares_methods():
    r=research(DATA)
    assert r["profile"]["rows"]==120 and r["profile"]["observed_days"]==15
    assert r["temporal_methods"]==3 and r["method_count"]==3
    assert r["decision"]=="anomaly_investigated" and r["focus"]["group"]=="A"
    assert r["focus"]["method"]==DEFAULT_DETECTOR
    a=next(x for x in r["comparison"] if x["group"]=="A")
    assert a["mad"]==a["cusum"]=="candidate" and a["consecutive"]=="within_rule"
    assert sum(x["positive_gap"] for x in r["drill_down"] if x["dimension"]=="product")==93
    assert len(r["evidence"])==12 and r["unavailable"] and r["synthetic_only"] is True
    assert next(e for e in r["evidence"] if e["group"]=="A" and e["method"]==CUSUM_ID)["score_type"]=="CUSUM"

def test_research_skips_inapplicable_methods():
    r=research(snapshot_at(DATA,"2026-12-12"))
    assert r["temporal_methods"]==1
    methods={m["method"]:m for m in r["methods"]}
    assert methods[DEFAULT_DETECTOR]["status"]=="executed"
    assert methods[CUSUM_ID]["status"]==methods[PERSISTENT_DETECTOR]["status"]=="skipped"
    assert r["decision"]=="no_temporal_candidate" and not r["drill_down"]

def test_research_no_candidate_stops_investigation(monkeypatch):
    import examples.research_engine as engine
    def forbidden(*args):raise AssertionError("Unexpected investigation")
    monkeypatch.setattr(engine,"investigate",forbidden)
    monkeypatch.setattr(engine,"explore",forbidden)
    r=research(snapshot_at(DATA,"2026-12-18"))
    assert r["decision"]=="no_temporal_candidate" and r["focus"] is None and not r["drill_down"]

def test_research_undated_descriptive_only():
    r=research(SAMPLE)
    assert r["decision"]=="descriptive_fallback" and r["temporal_methods"]==0
    assert r["focus"]["method"]=="gap-concentration-v1" and r["focus"]["group"]=="L1"
    assert all(x["status"]=="skipped" for x in r["methods"] if x["method"]!="gap-concentration-v1")
    assert all(x["candidates"]==0 for x in r["methods"])

def test_research_zero_plan_stops():
    rows=load_history_rows(DATA)
    for row in rows:row["plan"]=0
    r=research(dump(rows))
    assert r["decision"]=="insufficient_data" and r["method_count"]==0

def test_research_plan_and_monitor_integration(tmp_path):
    p=demo_plan("設備別にAuto Researchで分析手法を比較して")
    assert p.kind=="research"
    assert demo_plan("品番別で",p).kind=="research"
    assert demo_plan("設備別のCUSUMで異常検知",p).anomaly_detector==CUSUM_ID
    r=check_once(MonitorRequest(as_of=date(2026,12,19),detector_id=CUSUM_ID),Store(root=tmp_path))
    assert r.status=="alert" and r.investigated and r.llm_calls==0

def test_research_quality_rejects_mismatched_view(tmp_path):
    report=research(DATA)
    plan=AnalysisPlan(kind="research")
    put_manifest(tmp_path,"report",{0:report},0)
    put_manifest(tmp_path,"dashboard",{0:report},0)
    verify_exports(tmp_path,plan,[],report)
    put_manifest(tmp_path,"dashboard",{0:{**report,"method_count":99}},0)
    with pytest.raises(ValueError,match="dashboard"):
        verify_exports(tmp_path,plan,[],report)

def test_research_follows_cusum_when_daily_has_no_candidates():
    rows=load_history_rows(DATA)
    for row in rows:
        if row["equipment"]=="A" and row["date"]>="2026-12-13":
            row["actual"]=row["plan"]-(row["plan"]*8+50)//100
        elif row["equipment"]=="C" and row["date"]=="2026-12-19":
            row["actual"]=row["plan"]-(row["plan"]*7+50)//100
    r=research(dump(rows))
    assert r["focus"]["group"]=="A" and r["focus"]["method"]==CUSUM_ID
    assert r["decision"]=="anomaly_investigated"
    assert next(m for m in r["methods"] if m["method"]==DEFAULT_DETECTOR)["candidates"]==0

def test_unknown_columns_are_not_analyzed():
    data=SAMPLE.replace(b"plan,actual",b"plan,actual,sensor")
    lines=data.decode().splitlines()
    data=("\n".join([lines[0],*[line+",10" for line in lines[1:]]])+"\n").encode()
    r=research(data)
    assert next(c for c in r["columns"] if c["column"]=="sensor")["status"]=="not_analyzed"
    assert r["decision"]=="descriptive_fallback"
