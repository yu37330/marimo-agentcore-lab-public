"""AIに許可する読み取り専用の分析・モック実験ツール。"""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from examples.mock_simulator import describe, load_rows, simulate
from examples.exploration_engine import explore
from examples.detector_catalog import evaluate
from examples.research_engine import research
from shared.contracts import DetectorId

class GroupInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dimension: Literal["equipment","product","lane"]

class RecoveryInput(GroupInput):
    recovery_pct: int = Field(strict=True, ge=0, le=100)

class AnomalyInput(GroupInput):
    detector_id: DetectorId = "daily-shortfall-mad-v1"

def make_server(data: bytes):
    """Claude Agent SDKのin-process MCP。外部ファイル、shell、AWS操作を公開しない。"""
    from claude_agent_sdk import create_sdk_mcp_server, tool
    import json
    calls = 0

    def result(value):
        return {"content":[{"type":"text","text":json.dumps(value,ensure_ascii=False)}]}

    def bounded(value):
        value = dict(value)
        value["breakdown"] = value["breakdown"][:20]
        return value

    def budget():
        nonlocal calls
        calls += 1
        if calls > 8:
            raise ValueError("Analysis tool call limit reached")

    @tool("describe_production","Inspect synthetic input and grouped production metrics; not causal analysis.",GroupInput.model_json_schema())
    async def describe_production(args):
        try:
            budget()
            request=GroupInput.model_validate(args)
            return result(bounded(describe(load_rows(data),request.dimension)))
        except ValueError as exc:
            return {"content":[{"type":"text","text":str(exc)}],"isError":True}

    @tool("mock_recover_shortfall","Hypothetical recovery of positive observed production gaps, not a physical model or downtime/yield effect.",RecoveryInput.model_json_schema())
    async def mock_recover_shortfall(args):
        try:
            budget()
            request=RecoveryInput.model_validate(args)
            return result(bounded(simulate(load_rows(data),request.dimension,request.recovery_pct)))
        except ValueError as exc:
            return {"content":[{"type":"text","text":str(exc)}],"isError":True}

    @tool("explore_production","Run bounded mock exploration, compare dimensions, select focus and drill down; not causal inference.",GroupInput.model_json_schema())
    async def explore_production(args):
        try:
            budget()
            request=GroupInput.model_validate(args)
            return result(explore(load_rows(data),request.dimension))
        except ValueError as exc:
            return {"content":[{"type":"text","text":str(exc)}],"isError":True}

    @tool("detect_production_anomalies","Detect latest-day shortfall-rate candidates relative to historical median/MAD and drill down. Synthetic uncalibrated rule; choose daily, consecutive or CUSUM detector; not root cause.",AnomalyInput.model_json_schema())
    async def detect_production_anomalies(args):
        try:
            budget()
            request=AnomalyInput.model_validate(args)
            value=evaluate(data,request.dimension,request.detector_id)
            # エージェントへの返却だけを制限。Notebookの判定根拠は全件保存する。
            value=bounded(value)
            value["trend"]=[]
            return result(value)
        except ValueError as exc:
            return {"content":[{"type":"text","text":str(exc)}],"isError":True}

    @tool("research_production","Profile supported data, select eligible methods, compare findings, and investigate a candidate with a fixed mock policy. No causal inference.",GroupInput.model_json_schema())
    async def research_production(args):
        try:
            budget()
            request=GroupInput.model_validate(args)
            value=research(data,request.dimension)
            value["comparison"]=value["comparison"][:20]
            value["evidence"]=value["evidence"][:60]
            return result(value)
        except ValueError as exc:
            return {"content":[{"type":"text","text":str(exc)}],"isError":True}

    return create_sdk_mcp_server(name="factory",version="0.4.0",tools=[describe_production,mock_recover_shortfall,explore_production,detect_production_anomalies,research_production])
