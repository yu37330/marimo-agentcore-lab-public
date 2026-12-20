"""Claude SDK接続契約を検証する。ネットワークやモデル呼出しは行わない。"""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
import pytest
from agentcore.analysis_tools import make_server
from agentcore.planner import plan
from shared.contracts import AnalysisPlan

DATA=(Path(__file__).resolve().parents[1]/"examples"/"sample.csv").read_bytes()

def test_real_sdk_mcp_server_construction():
    server=make_server(DATA)
    assert server["type"]=="sdk" and server["name"]=="factory"

def test_tool_functions_and_budget(monkeypatch):
    import claude_agent_sdk as sdk
    from unittest.mock import Mock
    registered={}
    def tool(name,description,input_schema):
        assert input_schema["additionalProperties"] is False
        def decorate(fn):
            registered[name]=fn
            return fn
        return decorate
    monkeypatch.setattr(sdk,"tool",tool)
    monkeypatch.setattr(sdk,"create_sdk_mcp_server",Mock(return_value={"type":"sdk","name":"factory"}))
    make_server(DATA)
    async def check():
        result=await registered["describe_production"]({"dimension":"equipment"})
        assert json.loads(result["content"][0]["text"])["net_gap"]==209
        result=await registered["mock_recover_shortfall"]({"dimension":"product","recovery_pct":50})
        assert json.loads(result["content"][0]["text"])["projected"]==1397
        invalid=await registered["mock_recover_shortfall"]({"dimension":"product","recovery_pct":101})
        assert invalid["isError"]
        explored=await registered["explore_production"]({"dimension":"equipment"})
        exploration=json.loads(explored["content"][0]["text"])
        assert exploration["focus"]["gap"]==155 and exploration["focus"]["dimension"]=="lane"
        anomalies=await registered["detect_production_anomalies"]({"dimension":"equipment"})
        assert json.loads(anomalies["content"][0]["text"])["not_evaluable_count"]==4
        researched=await registered["research_production"]({"dimension":"equipment"})
        assert json.loads(researched["content"][0]["text"])["decision"]=="descriptive_fallback"
        for _ in range(2):
            await registered["describe_production"]({"dimension":"lane"})
        assert (await registered["describe_production"]({"dimension":"lane"}))["isError"]
    asyncio.run(check())

def test_claude_query_options_and_plan(monkeypatch):
    import claude_agent_sdk as sdk
    monkeypatch.setenv("AGENT_MODE","claude")
    monkeypatch.setenv("ANTHROPIC_MODEL","synthetic-test-only")
    monkeypatch.setattr(sdk,"ResultMessage",SimpleNamespace)
    async def query(*,prompt,options):
        assert options.tools==[]
        assert set(options.allowed_tools)=={"mcp__factory__describe_production","mcp__factory__mock_recover_shortfall","mcp__factory__explore_production","mcp__factory__detect_production_anomalies","mcp__factory__research_production"}
        assert "factory" in options.mcp_servers
        assert options.max_turns==6
        assert "Previous validated plan" in prompt
        yield SimpleNamespace(structured_output={"kind":"simulation","dimension":"product","mock_recovery_pct":30})
    monkeypatch.setattr(sdk,"query",query)
    result=asyncio.run(plan("30%",AnalysisPlan(kind="simulation",mock_recovery_pct=50),DATA))
    assert result.kind=="simulation" and result.mock_recovery_pct==30
