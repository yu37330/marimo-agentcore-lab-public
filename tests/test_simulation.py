import asyncio
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError
from examples.mock_simulator import load_rows, describe, simulate, levels_for
from shared.contracts import AnalysisPlan
from agentcore.planner import demo_plan
from agentcore.input_signature import bind_source, signature

ROOT=Path(__file__).resolve().parents[1]
DATA=(ROOT/"examples"/"sample.csv").read_bytes()

@pytest.mark.parametrize("dimension",["equipment","product","lane"])
def test_mock_baseline_and_bounds(dimension):
    rows=load_rows(DATA)
    zero=simulate(rows,dimension,0)
    middle=simulate(rows,dimension,50)
    full=simulate(rows,dimension,100)
    assert zero["actual"]==zero["projected"]==1291
    assert middle["recovered"]==106
    assert middle["projected"]==1397
    assert middle["projected_attainment_pct"]==93.13
    assert full["projected"]==1500 and full["remaining_positive_gap"]==0
    assert sum(g["projected"] for g in middle["breakdown"])==middle["projected"]
    assert all(g["projected"]<=g["plan"] for g in full["breakdown"])
    assert middle["mock_only"] is True
    assert describe(rows,dimension)["net_gap"]==209

def test_surplus_rows_not_reduced():
    rows=[{"equipment":"A","product":"P","lane":"L","plan":10,"actual":12},
          {"equipment":"A","product":"P","lane":"L","plan":10,"actual":6}]
    result=simulate(rows,"equipment",100)
    assert result["projected"]==22
    assert result["recovered"]==4
    assert result["remaining_positive_gap"]==0

@pytest.mark.parametrize("value",[-1,101,True,1.5])
def test_invalid_recovery(value):
    with pytest.raises(ValueError):
        simulate(load_rows(DATA),"equipment",value)
    with pytest.raises(ValidationError):
        AnalysisPlan(kind="simulation",mock_recovery_pct=value)

def test_plan_and_followup():
    first=demo_plan("設備別に生産未達の50%を回復するシミュレーション")
    assert first.kind=="simulation" and first.mock_recovery_pct==50
    second=demo_plan("品番別で30％にして",first)
    assert second.dimension=="product" and second.mock_recovery_pct==30
    assert levels_for(30)==[0,25,30,50,75,100]
    assert demo_plan("分析に戻して",second).kind=="analysis"
    assert AnalysisPlan.model_validate({"dimension":"lane"}).kind=="analysis"

def test_unsupported_physical_model():
    with pytest.raises(ValueError,match="physical"):
        demo_plan("設備停止率を半分にするシミュレーション")

def test_signature_binds_input_and_helper():
    source=(ROOT/"examples"/"analysis.py").read_text(encoding="utf-8")
    plan1=b'{"dimension":"equipment"}'
    plan2=b'{"dimension":"product"}'
    a=bind_source(source,DATA,plan1)
    b=bind_source(source,DATA,plan2)
    c=bind_source(source,DATA+b"\n",plan1)
    assert len({a,b,c})==3
    assert signature(DATA,plan1) in a
    assert signature(DATA,plan1,b"old")!=signature(DATA,plan1,b"new")
