from pathlib import Path
from datetime import date,timedelta
from hashlib import sha256
from uuid import uuid4
import csv
import io
import pytest
from examples.history_fixture import make_history
from examples.mock_simulator import load_rows,load_history_rows
from examples.anomaly_engine import detect
from agentcore.planner import demo_plan
from agentcore.exporter import load_inputs
from shared.contracts import RunRequest
from shared.storage import Store

SAMPLE=(Path(__file__).resolve().parents[1]/"examples"/"sample.csv").read_bytes()
HISTORY=make_history(SAMPLE)

def csv_bytes(rows):
    stream=io.StringIO()
    writer=csv.DictWriter(stream,fieldnames=["date","equipment","product","lane","plan","actual"],lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode()

def test_history_and_latest_day_compatibility():
    assert make_history(SAMPLE)==HISTORY
    assert len(load_history_rows(HISTORY))==120
    assert load_rows(HISTORY)==load_rows(SAMPLE)
    assert sum(r["actual"] for r in load_rows(HISTORY))==1291

def test_actual_demo_candidates_and_drilldown():
    report=detect(HISTORY,"equipment")
    assert report["as_of"]=="2026-12-19"
    assert report["planned"]==1500 and report["actual"]==1291
    assert report["candidate_count"]==2 and report["not_evaluable_count"]==0
    assert {r["group"] for r in report["breakdown"] if r["status"]=="candidate"}=={"A","C"}
    assert report["focus"]["group"]=="A"
    assert report["focus"]["rate_pct"]==23.25
    assert report["focus"]["history_count"]==14
    assert sum(r["positive_gap"] for r in report["drill_down"] if r["dimension"]=="product")==93

def test_no_lookahead_and_historical_normal_day():
    past=detect(HISTORY,"equipment",as_of="2026-12-18")
    truncated=csv_bytes([r for r in load_history_rows(HISTORY) if r["date"]<="2026-12-18"])
    assert past==detect(truncated,"equipment")
    assert past["candidate_count"]==0 and past["not_evaluable_count"]==0

def test_legacy_without_dates_is_not_evaluable():
    report=detect(SAMPLE)
    assert report["as_of"] is None
    assert report["candidate_count"]==0 and report["not_evaluable_count"]==4
    assert report["drill_down"]==[] and report["trend"]==[]

def test_missing_and_zero_plan_are_not_evaluable():
    rows=load_history_rows(HISTORY)
    rows=[r for r in rows if not (r["date"]=="2026-12-19" and r["equipment"]=="A")]
    for r in rows:
        if r["date"]=="2026-12-19" and r["equipment"]=="B":
            r["plan"]=0
    report=detect(csv_bytes(rows))
    by={r["group"]:r for r in report["breakdown"]}
    assert by["A"]["status"]==by["B"]["status"]=="not_evaluable"
    assert by["A"]["rate_pct"] is None and by["B"]["rate_pct"] is None

def test_short_history_is_not_evaluable():
    data=csv_bytes([r for r in load_history_rows(HISTORY) if r["date"]>="2026-12-15"])
    assert detect(data)["not_evaluable_count"]==4

def test_invalid_dates_rejected():
    with pytest.raises(ValueError):
        load_history_rows(HISTORY.replace(b"2026-12-05",b"2026-13-05"))

def test_anomaly_intent_and_context():
    p=demo_plan("設備別に異常検知して深掘り")
    assert p.kind=="anomaly"
    assert demo_plan("品番別に深掘り",p).kind=="anomaly"
    assert demo_plan("品番別に深掘り",p).dimension=="product"
    assert demo_plan("自動探索して",p).kind=="exploration"
    assert demo_plan("設備別の予実分析に戻して",p).kind=="analysis"

def test_snapshot_history_restores_exact_bytes(tmp_path):
    store=Store(root=tmp_path/"store")
    run=RunRequest(prompt="異常検知",analysis_id=uuid4())
    data,_=load_inputs(run,store)
    assert data==HISTORY
    p=tmp_path/"data.csv"
    p.write_bytes(data)
    store.put(f"workspaces/{run.analysis_id}/sample.csv",p)
    p.write_text('{"kind":"anomaly","dimension":"equipment"}',encoding="utf-8")
    store.put(f"workspaces/{run.analysis_id}/plan.json",p)
    child=RunRequest(prompt="品番別に深掘り",analysis_id=uuid4(),parent_analysis_id=run.analysis_id,expected_data_sha256=sha256(data).hexdigest())
    restored,plan=load_inputs(child,store)
    assert restored==HISTORY and plan.kind=="anomaly"
