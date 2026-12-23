"""公式CLIを使い、実際のPrepared exportを生成する。"""
import asyncio
import os
from hashlib import sha256
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from shared.contracts import AnalysisPlan, AnalysisResult, RunRequest
from shared.storage import Store
from shared.progress import runtime_reporter
from agentcore.planner import plan
from agentcore.input_signature import bind_source
from agentcore.quality import verify_exports
from examples.mock_simulator import levels_for, load_rows, simulate, describe
from examples.exploration_engine import explore
from examples.history_fixture import make_history
from examples.detector_catalog import evaluate, DEFAULT_DETECTOR
from examples.research_engine import research
from examples.measurement_engine import research_measurements
from examples.measurement_fixture import fixture_bytes
from examples.lens_revision_engine import revise_report
from shared.revision_recipe import recipe_digest

PROJECT = Path(__file__).resolve().parents[1]
STARTERS = {
    "dashboard": "marimo-studio/react:default",
    "report": "marimo-studio/typst:default",
    "slides": "marimo-studio/react:reveal",
}

def studio(work: Path, *args: str):
    # 同じPython環境にインストールしたCLIを使う。
    executable = Path(sys.executable).parent / ("marimo-studio.exe" if os.name == "nt" else "marimo-studio")
    command = [str(executable), *args, "--target", "analysis.py"]
    subprocess.run(command, cwd=work, check=True, timeout=360)

def export_views(work: Path, selected: AnalysisPlan, *, static_title: str | None = None):
    if os.name == "nt":
        raise RuntimeError("Studio export requires Linux/WSL or macOS (loro has no Windows wheel)")
    for view, starter in STARTERS.items():
        studio(work, "view", "create", view, "--starter", starter)
        # mo.ui.sliderのfrontend値を全候補について事前計算する。
        view_dir = work / "studio" / "analysis" / view
        if view in ("dashboard", "slides") and static_title is None and selected.kind not in ("exploration","anomaly","research","measurement_research"):
            if selected.kind == "simulation":
                # カスタムstepsのスライダーはfrontend値に数値そのものではなくindexを使う。
                levels = levels_for(selected.mock_recovery_pct)
                indices = list(range(len(levels)))
                default = levels.index(selected.mock_recovery_pct)
                states = f"schema: marimo-export.states.v1\ndefault_state: matrix-{default:06d}\nmatrix:\n  recovery: {indices}\n"
            else:
                states = "schema: marimo-export.states.v1\ndefault_state: matrix-000000\nmatrix:\n  threshold: [0, 20, 40]\n"
            (view_dir / "states.yaml").write_text(states,encoding="utf-8")
        if view == "dashboard" and (static_title is not None or selected.kind in ("exploration","anomaly","research","measurement_research")):
            # 公式スターターの構造・ロック・CSSを維持し、タイトルと値の投影だけ追加する。
            app_source = view_dir / "src" / "App.tsx"
            text = app_source.read_text(encoding="utf-8")
            expected = 'const VIEW_TITLE = "Dashboard";'
            if expected not in text or '</section>' not in text:
                raise ValueError("Upstream React starter changed: review the template")
            title = static_title or {"anomaly":"日次異常モニタリング","exploration":"自動探索ラボ（モック）","research":"Auto Research（モック）","measurement_research":"Measurement Auto Research"}[selected.kind]
            text = text.replace(expected, f'const VIEW_TITLE = "{title}";', 1)
            # データ検証用の値を投影。計算や図表はNotebookのセルに委譲する。
            text = text.replace('</section>', '<div hidden><span mo-value="report" /></div></section>', 1)
            app_source.write_text(text, encoding="utf-8")
        if view == "dashboard" and selected.kind == "simulation":
            for name in ("App.tsx", "style.css"):
                shutil.copy2(PROJECT / "examples" / "studio" / "simulation" / name, view_dir / "src" / name)
        if view == "report":
            # 公式Typst starterのNotebook値を実データに接続する。
            template = view_dir / "main.typ"
            source = template.read_text(encoding="utf-8")
            placeholder = "#let report = none"
            binding = '#let report = marimo_value("report", default: none)'
            if placeholder in source:
                template.write_text(source.replace(placeholder, binding), encoding="utf-8")
            elif binding not in source:
                raise RuntimeError("Unknown Typst starter; review the binding")
        studio(work, "view", "export", view, "--output", f"dist/{view}", "--runtime", "zero-python")
        if not (work / "dist" / view / "index.html").is_file():
            raise RuntimeError(f"Missing {view}/index.html")

def require_local_measurements(store):
    if store.bucket or os.environ.get("ARTIFACT_BUCKET") or os.environ.get("AGENT_RUNTIME_ARN"):
        raise ValueError("Measurement research is local synthetic-only")

def load_inputs(request: RunRequest, store: Store) -> tuple[bytes, AnalysisPlan | None]:
    if request.parent_analysis_id is None:
        if request.dataset=="measurements":
            require_local_measurements(store)
            return fixture_bytes(),None
        # 新規実行には合成15日履歴を付与する。過去の保存スナップショットは改変しない。
        return make_history((PROJECT / "examples" / "sample.csv").read_bytes()), None
    # 保存済みのプランで入力契約を判別し、元のデータを復元する。
    prefix = f"workspaces/{request.parent_analysis_id}"
    previous = AnalysisPlan.model_validate_json(store.read_bytes(f"{prefix}/plan.json", max_bytes=4096))
    measurement=previous.kind=="measurement_research"
    if measurement:
        require_local_measurements(store)
    filename="measurements.json" if measurement else "sample.csv"
    data = store.read_bytes(f"{prefix}/{filename}")
    if sha256(data).hexdigest() != request.expected_data_sha256:
        raise ValueError("Parent snapshot digest mismatch")
    return data, previous

async def run_analysis(request: RunRequest, store=None) -> AnalysisResult:
    store = store or Store()
    report = runtime_reporter(request, store)
    data, previous = await asyncio.to_thread(load_inputs, request, store)
    report("snapshot_loaded")
    if request.quality_focus is not None:
        require_local_measurements(store)
        if previous is None or previous.kind!="measurement_research" or data!=fixture_bytes():
            raise ValueError("Revision requires the local synthetic measurement snapshot")
        if request.expected_recipe_sha256!=recipe_digest():
            raise ValueError("Recipe version changed")
        selected=AnalysisPlan(kind="measurement_research",quality_focus=request.quality_focus)
        report("plan_selected")
        return await asyncio.to_thread(build_and_publish,request,selected,data,store,mode="demo")
    if request.dataset=="measurements" or (previous and previous.kind=="measurement_research"):
        # 固定の合成データ研究。実際のLLMは呼ばず、任意の指示に対応したふりをしない。
        if request.prompt not in ("測定データのAuto Research","測定データを再分析"):
            raise ValueError("Measurement dataset supports only the fixed Auto Research workflow")
        selected=AnalysisPlan(kind="measurement_research")
        report("plan_selected")
        return await asyncio.to_thread(build_and_publish,request,selected,data,store,mode="demo")
    selected = await plan(request.prompt, previous, data)
    if selected.kind=="measurement_research":
        raise ValueError("Select the measurement dataset explicitly")
    report("plan_selected")
    return await asyncio.to_thread(build_and_publish, request, selected, data, store)

def build_and_publish(request, selected, data: bytes, store: Store, *, mode=None) -> AnalysisResult:
    if selected.kind == "unsupported":
        raise ValueError(selected.unsupported_reason)
    report = runtime_reporter(request, store)
    rows = [] if selected.kind in ("anomaly","research","measurement_research") else load_rows(data)
    plan_data = selected.model_dump_json().encode("utf-8")
    recipe=None
    if selected.quality_focus is not None:
        require_local_measurements(store)
        recipe=recipe_digest()
        if (request.quality_focus!=selected.quality_focus or request.expected_recipe_sha256!=recipe or
                request.expected_data_sha256!=sha256(data).hexdigest() or data!=fixture_bytes()):
            raise ValueError("Revision recipe or snapshot mismatch")
    if selected.kind == "simulation":
        computed = simulate(rows, selected.dimension, selected.mock_recovery_pct)
        summary = (
            f"モック：未達を {computed['recovery_pct']}% 回復する仮定で、"
            f"生産数 {computed['actual']:,}→{computed['projected']:,} 個。"
            "実工程の予測ではありません。"
        )
    elif selected.kind == "anomaly":
        computed = evaluate(data,selected.dimension,selected.anomaly_detector or DEFAULT_DETECTOR)
        focus=computed["focus"]
        summary=f"異常候補 {computed['candidate_count']}件、判定不能 {computed['not_evaluable_count']}件。"
        if focus:
            summary+=f" {computed['dimension_label']} {focus['group']} の未達率 {focus['rate_pct']:.2f}% を深掘り。"
        summary+=" 合成データの未校正ルールによる判定です。"
    elif selected.kind == "measurement_research":
        require_local_measurements(store)
        computed=research_measurements(data)
        mode="demo"
        summary=f"測定データの自動調査モック：{computed['method_count']}手法、候補{computed['candidate_count']}件、判定不能{computed['not_evaluable_count']}件。未校正の合成データです。"
        if selected.quality_focus is not None:
            computed=revise_report(computed,selected.quality_focus)
            summary=f"設備{selected.quality_focus}の不良率推移。検証済みの固定レシピによる合成データ分析。"
    elif selected.kind == "research":
        computed=research(data,selected.dimension)
        focus=computed["focus"]
        summary=f"Auto Researchモック：{computed['method_count']}手法を実行。"
        if focus:
            summary+=f" {focus['label']} {focus['group']} を調査対象に選択（{focus['basis']}）。"
        else:
            summary+="追加調査対象なし。"
        summary+=" 未校正の合成データ分析です。"
    elif selected.kind == "exploration":
        computed = explore(rows,selected.dimension)
        focus = computed["focus"]
        summary = (f"自動探索モック：{focus['label']} {focus['top_group']} の正の未達 {focus['gap']} 個を優先調査候補に選択。"
                   if focus else "自動探索モック：追加探索の対象なし。")
        summary += " 因果関係を確定するものではありません。"
    else:
        computed = describe(rows, selected.dimension)
        summary = f"合成データを {selected.dimension} 別に集計。計画 {computed['planned']:,} 個、実績 {computed['actual']:,} 個。"
    report("calculated")
    with TemporaryDirectory(prefix="marimo-analysis-") as tmp:
        work = Path(tmp)
        template = {"simulation":"simulation.py","exploration":"exploration_notebook.py","anomaly":"anomaly_notebook.py","research":"research_notebook.py","measurement_research":"measurement_notebook.py"}.get(selected.kind,"analysis.py")
        if selected.quality_focus is not None:
            template="lens_workbench.py"
        source = (PROJECT / "examples" / template).read_text(encoding="utf-8")
        if selected.quality_focus is not None:
            marker="focus_equipment = None  # FACTORY_LENS_FOCUS"
            if source.count(marker)!=1:
                raise ValueError("Unexpected quality template")
            source=source.replace(marker,f"focus_equipment = {selected.quality_focus!r}  # FACTORY_LENS_FOCUS")
        helper = b""
        if selected.kind in ("simulation","exploration","anomaly"):
            helper = (PROJECT / "examples" / "mock_simulator.py").read_bytes()
            (work / "mock_simulator.py").write_bytes(helper)
        if selected.kind == "exploration":
            exploration_helper=(PROJECT / "examples" / "exploration_engine.py").read_bytes()
            (work / "exploration_engine.py").write_bytes(exploration_helper)
            helper+=b"\x00"+exploration_helper
        if selected.kind == "anomaly":
            anomaly_helper=(PROJECT / "examples" / "anomaly_engine.py").read_bytes()
            (work / "anomaly_engine.py").write_bytes(anomaly_helper)
            catalog_helper=(PROJECT / "examples" / "detector_catalog.py").read_bytes()
            (work / "detector_catalog.py").write_bytes(catalog_helper)
            cusum_helper=(PROJECT / "examples" / "cusum_detector.py").read_bytes()
            (work / "cusum_detector.py").write_bytes(cusum_helper)
            helper+=b"\x00"+anomaly_helper+b"\x00"+catalog_helper+b"\x00"+cusum_helper
        if selected.kind=="research":
            names=("mock_simulator.py","anomaly_engine.py","detector_catalog.py","cusum_detector.py","exploration_engine.py","research_engine.py")
            blobs=[]
            for name in names:
                blob=(PROJECT/"examples"/name).read_bytes()
                (work/name).write_bytes(blob)
                blobs.append(blob)
            helper=b"\x00".join(blobs)
        if selected.kind=="measurement_research":
            blobs=[]
            names=("measurement_contracts.py","measurement_engine.py")
            if selected.quality_focus is not None:
                names+=("lens_revision_engine.py",)
            for name in names:
                blob=(PROJECT/"examples"/name).read_bytes()
                (work/name).write_bytes(blob)
                blobs.append(blob)
            helper=b"\x00".join(blobs)
        bound = bind_source(source,data,plan_data,helper)
        (work / "analysis.py").write_text(bound,encoding="utf-8",newline="\n")
        (work / "analysis_source.py").write_text(source,encoding="utf-8",newline="\n")
        filename="measurements.json" if selected.kind=="measurement_research" else "sample.csv"
        (work / filename).write_bytes(data)
        # uvの依存環境とCLIをNotebookにも使用する。
        shutil.copy2(PROJECT / "pyproject.toml", work / "pyproject.toml")
        if (PROJECT / "uv.lock").exists():
            shutil.copy2(PROJECT / "uv.lock", work / "uv.lock")
        (work / "plan.json").write_bytes(plan_data)
        import json
        (work / "metrics.json").write_text(json.dumps(computed,ensure_ascii=False),encoding="utf-8")
        if selected.quality_focus is not None:
            export_views(work,selected,static_title=f"品質推移 — 設備{selected.quality_focus}")
        else:
            export_views(work,selected)
        report("exported")
        verify_exports(work,selected,rows,computed)
        if recipe is not None and recipe_digest()!=recipe:
            raise ValueError("Recipe changed during export")
        report("verified")
        for view in STARTERS:
            store.publish(request.analysis_id, view, work / "dist" / view)
        # Notebookと入力データを閲覧用APIで公開しない。
        for name in ("analysis.py", "analysis_source.py", "plan.json", "sample.csv", "pyproject.toml", "uv.lock", "mock_simulator.py", "exploration_engine.py", "anomaly_engine.py", "detector_catalog.py", "cusum_detector.py", "research_engine.py", "measurements.json", "measurement_contracts.py", "measurement_engine.py", "lens_revision_engine.py", "metrics.json"):
            if (work / name).is_file():
                store.put(f"workspaces/{request.analysis_id}/{name}", work / name)
        for file in (work / "studio").rglob("*"):
            if file.is_file() and not any(p in ("node_modules", ".git") for p in file.parts):
                store.put(f"workspaces/{request.analysis_id}/{file.relative_to(work).as_posix()}", file)
    report("published")
    return AnalysisResult(
        analysis_id=request.analysis_id,
        summary=summary,
        artifacts={view: f"/artifacts/{request.analysis_id}/{view}/index.html" for view in STARTERS},
        mode=mode or os.environ.get("AGENT_MODE", "demo"),
        plan=selected,
        data_sha256=sha256(data).hexdigest(),recipe_sha256=recipe,
    )
