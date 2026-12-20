"""信頼済み分析部品の選択。デモはルール、Claudeは制限付きツール＋構造化プラン。"""
import os
import re
import unicodedata
from shared.contracts import AnalysisPlan

def demo_plan(prompt: str, previous: AnalysisPlan | None = None) -> AnalysisPlan:
    text=unicodedata.normalize("NFKC",prompt).lower()
    if "品番" in text or "product" in text:
        dimension="product"
    elif "レーン" in text or "lane" in text:
        dimension="lane"
    elif "設備" in text or "equipment" in text:
        dimension="equipment"
    else:
        dimension=previous.dimension if previous else "equipment"
    explicit_sim=any(t in text for t in ("シミュレ","simulation","what-if","回復","what if","仮に","した場合","したら","シナリオ","改善率","半分"))
    explicit_analysis=any(t in text for t in ("分析に戻","集計に戻","予実分析","通常分析"))
    explicit_explore=any(t in text for t in ("自動探索","深掘り","探索分析","探索して","explore","原因候補","要因候補"))
    explicit_anomaly=any(t in text for t in ("異常検知","異常候補","異常分析","異常監視","anomaly","anomalies","cusum","累積偏差"))
    explicit_research=any(t in text for t in ("auto research","autoresearch","自動リサーチ","分析手法を比較","仮説を比較","プロファイリング"))
    if not explicit_sim and not explicit_analysis and (explicit_research or (
            previous is not None and previous.kind=="research" and not explicit_anomaly and not explicit_explore)):
        return AnalysisPlan(dimension=dimension,kind="research")
    explicit_general_explore=any(t in text for t in ("自動探索","探索分析","探索して","explore"))
    if not explicit_sim and not explicit_analysis and (explicit_anomaly or (
            previous is not None and previous.kind=="anomaly" and not explicit_general_explore)):
        detector="daily-shortfall-cusum-v1" if any(t in text for t in ("cusum","累積偏差")) else "daily-shortfall-consecutive-v1" if any(t in text for t in ("3日連続","三日連続","連続検知","consecutive")) else (
            previous.anomaly_detector if previous and previous.kind=="anomaly" and not explicit_anomaly else None)
        return AnalysisPlan(dimension=dimension,kind="anomaly",anomaly_detector=detector)
    if not explicit_sim and not explicit_analysis and (explicit_explore or (previous is not None and previous.kind=="exploration")):
        return AnalysisPlan(dimension=dimension,kind="exploration")
    inherited=previous is not None and previous.kind=="simulation" and not explicit_analysis
    if explicit_sim or inherited:
        if any(t in text for t in ("停止率","停止時間","歩留まり","投入遅れ","downtime","yield")):
            raise ValueError("Mock supports only observed shortfall recovery, not physical downtime/yield simulation")
        match=re.search(r"([+-]?\d+(?:\.\d+)?)\s*%",text)
        if match:
            number=float(match.group(1))
            if not number.is_integer() or not 0<=number<=100:
                raise ValueError("Recovery must be an integer from 0 to 100")
            pct=int(number)
        else:
            ratio=re.search(r"(?<!\d)(\d+)\s*割",text)
            pct=int(ratio.group(1))*10 if ratio else 50 if "半分" in text else (
                previous.mock_recovery_pct if inherited else 50)
        return AnalysisPlan(dimension=dimension,kind="simulation",mock_recovery_pct=pct)
    return AnalysisPlan(dimension=dimension)

async def plan(prompt: str, previous: AnalysisPlan | None = None, data: bytes | None = None) -> AnalysisPlan:
    if os.environ.get("AGENT_MODE", "demo") == "demo":
        return demo_plan(prompt,previous)
    from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, query
    from agentcore.analysis_tools import make_server
    if data is None:
        raise ValueError("Claude planning requires a verified input snapshot")
    model=os.environ["ANTHROPIC_MODEL"]
    options=ClaudeAgentOptions(
        tools=[], allowed_tools=["mcp__factory__describe_production","mcp__factory__mock_recover_shortfall","mcp__factory__explore_production","mcp__factory__detect_production_anomalies","mcp__factory__research_production"],
        mcp_servers={"factory":make_server(data)}, setting_sources=[], max_turns=6,
        model=model, env={"CLAUDE_CODE_USE_BEDROCK":"1"},
        system_prompt=(
            "You are planning analysis of synthetic manufacturing data. Inspect the snapshot with describe_production. "
            "For observed shortfall recovery only, use mock_recover_shortfall, a deterministic hypothetical calculation. "
            "It does not estimate downtime, yield, physical causes, or real-world effects. Never fabricate results. "
            "For autonomous exploration use explore_production and return kind=exploration with mock_recovery_pct=null. "
            "The exploration policy selects a focus from observed data and does not establish causal effects. "
            "For daily anomaly candidates, use detect_production_anomalies and return kind=anomaly. The rule uses past dated observations only; insufficient history is not evaluable, not normal. "
            "For three consecutive daily detections set anomaly_detector=daily-shortfall-consecutive-v1; for CUSUM set daily-shortfall-cusum-v1; otherwise daily-shortfall-mad-v1 or null. "
            "For data profiling and comparing applicable hypotheses use research_production and return kind=research with anomaly_detector=null. Do not interpret agreement of dependent methods as independent evidence. "
            "Measurement research requires an explicitly selected separate dataset and is not available for this production CSV. Never return kind=measurement_research here. "
            "Set anomaly_detector=null for non-anomaly plans. Other descriptive and simulation tools use only the latest day's data. "
            "Return kind=analysis with mock_recovery_pct=null for descriptive analysis, or kind=simulation and an integer 0-100 "
            "for explicitly requested positive-shortfall recovery. Preserve previous parameters unless changed. "
            "If a physical simulation or unsupported operation is requested, return kind=unsupported and a short explanation. "
            "Never execute arbitrary Python, shell, or access external data. Output the structured plan."
        ),
        output_format={"type":"json_schema","schema":AnalysisPlan.model_json_schema()},
    )
    context=f"Previous validated plan: {previous.model_dump_json()}\n" if previous else ""
    async for message in query(prompt=context+prompt,options=options):
        if isinstance(message,ResultMessage) and message.structured_output is not None:
            selected=AnalysisPlan.model_validate(message.structured_output)
            if selected.kind=="unsupported":
                raise ValueError(selected.unsupported_reason or "Unsupported analysis")
            return selected
    raise RuntimeError("Claude did not return a valid analysis plan")
