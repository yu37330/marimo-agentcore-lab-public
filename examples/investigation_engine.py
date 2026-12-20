"""固定の分析メニューを保存済み合成データへ適用する。LLMや任意コードは呼ばない。"""
from hashlib import sha256
from pathlib import Path
import importlib.metadata as md
from shared.investigation_contracts import DatasetContext,Analyze,Evidence
from shared.contracts import AnalysisPlan
from examples.mock_simulator import load_history_rows,load_rows,describe,simulate
from examples.history_fixture import make_history
from examples.measurement_contracts import MeasurementBundle
from examples.measurement_fixture import fixture_bytes
from examples.measurement_engine import research_measurements,CATALOG
from examples.research_engine import research

ROOT=Path(__file__).resolve().parents[1]
FILES=("examples/investigation_engine.py","examples/mock_simulator.py","examples/history_fixture.py",
    "examples/measurement_fixture.py","examples/measurement_contracts.py","examples/measurement_engine.py",
    "examples/research_engine.py","examples/exploration_engine.py","examples/anomaly_engine.py",
    "examples/cusum_detector.py","examples/detector_catalog.py","shared/investigation_contracts.py")

def recipe_digest():
    h=sha256(b"investigation-engine-v1\0")
    for name in FILES:
        h.update(name.encode()+b"\0"+(ROOT/name).read_text(encoding="utf-8").encode()+b"\0")
    for package in ("numpy","pydantic"):
        h.update(package.encode()+b"="+md.version(package).encode()+b"\0")
    return h.hexdigest()

def snapshot_context(repo,pid,aid):
    run=repo.run(pid,aid)
    plan=run.result.plan
    if not plan or not run.result.data_sha256 or run.result.mode!="demo" or run.result.analysis_id!=aid:
        raise ValueError("Select a verified local synthetic analysis")
    prefix=f"workspaces/{aid}"
    stored=AnalysisPlan.model_validate_json(repo.store.read_bytes(f"{prefix}/plan.json",max_bytes=4096))
    if stored!=plan:
        raise ValueError("Stored analysis plan mismatch")
    measurement=plan.kind=="measurement_research"
    filename="measurements.json" if measurement else "sample.csv"
    data=repo.store.read_bytes(f"{prefix}/{filename}",max_bytes=4*1024*1024)
    digest=sha256(data).hexdigest()
    if digest!=run.result.data_sha256:
        raise ValueError("Snapshot digest mismatch")
    if measurement:
        if data!=fixture_bytes():
            raise ValueError("Only the fixed measurement fixture is supported")
        b=MeasurementBundle.model_validate_json(data)
        ctx=DatasetContext(source_analysis_id=aid,kind="measurements",data_sha256=digest,
            as_of=b.as_of.isoformat(),records={k:len(getattr(b,k)) for k in ("quality","cycles","sensors")},
            fields=["day","equipment","quality.inspected","quality.defective","cycles.sample_id","cycles.duration_s",
                    "sensors.sample_id","sensors.temperature_c","sensors.vibration_mm_s","sensors.current_a"],
            unavailable=["品番・材料ロットとの結合キー","不良モード","手直し率・復旧時間","設備停止理由","工程イベント・納期"])
    else:
        if data!=make_history((ROOT/"examples"/"sample.csv").read_bytes()):
            raise ValueError("Only the fixed dated production fixture is supported")
        rows=load_history_rows(data)
        ctx=DatasetContext(source_analysis_id=aid,kind="production",data_sha256=digest,
            as_of=max(r["date"] for r in rows),records={"production":len(rows)},
            fields=["date","equipment","product","lane","plan","actual"],
            unavailable=["工程開始・終了イベント","不良数・検査数","手直し・停止時間","材料・受注納期","センサー値"])
    return ctx,data

def execute(ctx:DatasetContext,data:bytes,request:Analyze)->Evidence:
    if sha256(data).hexdigest()!=ctx.data_sha256:
        raise ValueError("Investigation snapshot changed")
    method=request.method
    if method!="profile" and ((ctx.kind=="measurements")!=(method in ("quality","cycle","sensor"))):
        raise ValueError("This analysis is not available for the selected dataset")
    digest=recipe_digest()
    summary="";columns=[];rows=[];facts={};limitation="";next_check=""
    if method=="profile":
        summary=f"保存済み{ctx.kind}データを確認。対象日 {ctx.as_of}。"
        columns=["データ","行数"];rows=[[k,v] for k,v in ctx.records.items()]
        facts={"fields":ctx.fields,"unavailable":ctx.unavailable,"records":ctx.records}
        limitation="異なる観測粒度を行番号で結合できません。未取得項目の値や原因は推定しません。"
        next_check="不足データ: "+"、".join(ctx.unavailable)+"。現場の観察を仮説として登録してください。"
        method_id="investigation-profile-v1"
    elif ctx.kind=="measurements":
        report=research_measurements(data)
        spec=CATALOG[("quality","cycle","sensor").index(method)]
        findings=[r for r in report["breakdown"] if r["method"]==spec["id"] and (request.equipment is None or r["equipment"]==request.equipment)]
        if not findings:raise ValueError("Equipment not in this snapshot")
        labels={"candidate":"候補","within_rule":"今回のルール非該当","not_evaluable":"判定不能"}
        columns=["設備","基準 "+spec["unit"],"当日 "+spec["unit"],"上側基準","判定","根拠"]
        rows=[[r["equipment"],r["baseline_value"],r["current_value"],r["limit"],labels[r["status"]],r["reason"]] for r in findings]
        hits=[r["equipment"] for r in findings if r["status"]=="candidate"]
        unknown=sum(r["status"]=="not_evaluable" for r in findings)
        summary=f"{spec['title']}：対象{len(findings)}設備、候補{len(hits)}件、判定不能{unknown}件。"+("候補設備 "+", ".join(hits)+"。" if hits else "")
        facts={"rule":spec["rule"],"baseline_start":report["baseline_start"],"findings":findings}
        if method=="quality":
            groups={r["equipment"] for r in findings}
            facts["quality_trend"]=[r for r in report["quality_trend"] if r["equipment"] in groups]
        limitation=report["limitation"]
        next_check={"quality":"品番構成・材料・検査条件・不良モードを確認。",
                    "cycle":"段取り・作業条件・品番構成・停止時間を確認。",
                    "sensor":"センサー同期・校正・設備負荷と実際の異常記録を確認。"}[method]
        method_id=spec["id"]
    else:
        dim=request.dimension
        if method=="production_summary":
            result=describe(load_rows(data),dim)
            summary=f"対象日の計画{result['planned']}個、実績{result['actual']}個、達成率{result['attainment_pct']}%。正の未達{result['recoverable_gap']}個。"
            columns=["グループ","計画","実績","正の未達"]
            rows=[[r["group"],r["plan"],r["actual"],r["positive_gap"]] for r in result["breakdown"]]
            facts=result;method_id="investigation-production-summary-v1"
            limitation="当日集計。正の未達と純未達は異なる。未達の物理原因は未確認。"
            next_check="設備・品番・レーンの別軸で比較し、現場仮説を登録。"
        elif method=="production_research":
            result=research(data,dim)
            summary=f"固定Auto Researchで{result['method_count']}手法を実行。"+(f"調査候補 {result['focus']['group']}。" if result["focus"] else "追加候補なし。")
            columns=["手法","グループ","判定","当日未達率%","基準%"]
            rows=[[r["method"],r["group"],r["status"],r["rate_pct"],r["baseline_pct"]] for r in result["evidence"]]
            facts=result;method_id=result["model"];limitation=result["limitation"];next_check=result["next_action"]
        else:
            result=simulate(load_rows(data),dim,request.recovery_pct)
            summary=f"正の未達を{request.recovery_pct}%回復すると仮定した場合、実績{result['actual']}→{result['projected']}個（モック）。"
            columns=["グループ","実績","仮定回復","仮定後"]
            rows=[[r["group"],r["actual"],r["recovered"],r["projected"]] for r in result["breakdown"]]
            facts=result;method_id=result["model"]
            limitation="観測未達の仮定計算。実際の改善施策の効果予測、因果関係、設備制約の検証ではない。"
            next_check="具体的な施策と制約を定義し、検証済みシミュレーターや実績で評価する。"
    if recipe_digest()!=digest:raise ValueError("Analysis recipe changed during calculation")
    return Evidence(kind="calculated",method_id=method_id,recipe_sha256=digest,
        source_analysis_id=ctx.source_analysis_id,data_sha256=ctx.data_sha256,as_of=ctx.as_of,
        summary=summary,columns=columns,rows=rows,facts=facts,limitation=limitation,next_check=next_check)
