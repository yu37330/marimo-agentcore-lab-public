from pathlib import Path
from examples.mock_simulator import load_rows
from examples.exploration_engine import explore
from agentcore.planner import demo_plan

DATA=(Path(__file__).resolve().parents[1]/"examples"/"sample.csv").read_bytes()

def test_data_driven_exploration():
    rows=load_rows(DATA)
    result=explore(rows)
    assert result["actual"]==1291 and result["recoverable_gap"]==209
    assert result["focus"]["gap"]==max(c["gap"] for c in result["breakdown"] if c["eligible"])
    assert [s["action"] for s in result["trace"]]==["profile","scan","focus","drill_down","recommend_check"]
    assert result["mock_only"] is True
    for dim in {r["dimension"] for r in result["drill_down"]}:
        assert sum(r["gap"] for r in result["drill_down"] if r["dimension"]==dim)==result["focus"]["gap"]

def test_no_gap_stops_exploration():
    rows=load_rows(DATA)
    for row in rows:
        row["actual"]=row["plan"]
    result=explore(rows)
    assert result["focus"] is None and result["drill_down"]==[]
    assert "stop" in [s["action"] for s in result["trace"]]

def test_preferred_is_tie_breaker_not_forced():
    rows=[{"equipment":"A","product":"P","lane":"L1","plan":100,"actual":0},
          {"equipment":"B","product":"P","lane":"L2","plan":100,"actual":0},
          {"equipment":"C","product":"Q","lane":"L1","plan":100,"actual":100}]
    assert explore(rows,"equipment")["focus"]["dimension"]=="product"

def test_exploration_intent_and_followup():
    p=demo_plan("生産未達を自動探索して")
    assert p.kind=="exploration"
    assert demo_plan("品番別に深掘り",p).kind=="exploration"
    assert demo_plan("設備別予実分析に戻して",p).kind=="analysis"
