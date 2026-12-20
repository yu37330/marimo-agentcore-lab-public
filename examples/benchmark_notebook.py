import marimo

__generated_with = "0.25.2"
app = marimo.App(width="medium")

@app.cell
def _():
    import json
    import hashlib
    from pathlib import Path
    import marimo as mo
    import pandas as pd
    import plotly.express as px
    return Path, hashlib, json, mo, pd, px

@app.cell
def _(Path, hashlib, json):
    expected_input = None  # FACTORY_INPUT_SIGNATURE
    _root=Path(__file__).resolve().parent
    _data=(_root/"cases.json").read_bytes()
    _config=(_root/"benchmark_config.json").read_bytes()
    _helper=b"\x00".join((_root/name).read_bytes() for name in (
        "mock_simulator.py","anomaly_engine.py","cusum_detector.py","detector_catalog.py","detector_benchmark.py"))
    if expected_input is not None and hashlib.sha256(_data+b"\x00"+_config+b"\x00"+_helper).hexdigest()!=expected_input:
        raise ValueError("Benchmark input fingerprint mismatch")
    from detector_benchmark import benchmark
    report,_predictions=benchmark(json.loads(_data),json.loads(_config))
    return (report,)

@app.cell
def _(mo,report):
    mo.md(f"""# Detector Evaluation Lab（合成データ）

**{report['case_count']}ケース**（選定用 {report['selection_cases']}、未使用seed評価 {report['heldout_cases']}）／ 各{report['eval_days_per_case']}日

選定用シナリオにおける候補：**{report['selection_candidate']}**

選定用損失 {report['selection_loss']} ／ 未使用seed評価損失 {report['heldout_loss']}（件数・分母が異なるので直接比較しない）

{report['interpretation']}

{report['limitations']}""")
    return

@app.cell
def _(pd,px,report):
    _df=pd.DataFrame(report["heldout"])
    _fig=px.bar(_df,x="method",y=["recall_pct","coverage_pct","episode_recall_pct"],
        barmode="group",labels={"method":"検知手法","value":"比率（%）","variable":"指標"},
        title="未使用seed評価 — 再現率・判定可能率・エピソード検知率")
    _fig.update_yaxes(range=[0,100])
    _fig
    return

@app.cell
def _(mo,report):
    _fmt=lambda v:"—" if v is None else str(v)
    _lines=["## 1. 選定用 / 未使用seed評価"]
    for _key,_title in (("calibration","選定用"),("heldout","未使用seed")):
        _lines+=["",f"### {_title}","","| 手法 | 判定可能% | Precision% | Recall% | FPR% | エピソード検知% | 遅れ中央値(日) | 仮定損失 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|"]
        for _r in report[_key]:
            _lines.append("| "+" | ".join(_fmt(_r[k]) for k in ("method","coverage_pct","precision_pct","recall_pct","fpr_pct","episode_recall_pct","median_delay_days","loss"))+" |")
    _lines+=["","Recallの分母には陽性の判定不能を含める。FPRは判定可能な陰性のみ。遅れは検知成功例のみ。仮定損失 = FP + 3×(FN + 陽性判定不能) + 陰性判定不能。"]
    mo.md("\n".join(_lines))
    return

@app.cell
def _(mo,report):
    _lines=["## 2. 混同行列と判定不能（件数）","","| 評価区分 | 手法 | TP | FP | TN | FN | 陽性判定不能 | 陰性判定不能 |",
        "|---|---|---:|---:|---:|---:|---:|---:|"]
    for _r in report["counts"]:
        _lines.append("| "+" | ".join(str(_r[k]) for k in ("split","method","tp","fp","tn","fn","unknown_positive","unknown_negative"))+" |")
    mo.md("\n".join(_lines))
    return

@app.cell
def _(mo,report):
    _lines=["## 3. シナリオ別の未使用seed評価","","| シナリオ | 手法 | Recall% | FP | 判定不能 | 検知エピソード | 遅れ中央値(日) |",
        "|---|---|---:|---:|---:|---:|---:|"]
    for _r in report["scenarios"]:
        _lines.append("| "+" | ".join("—" if _r[k] is None else str(_r[k]) for k in ("scenario","method","recall_pct","false_positive","unknown","episodes_detected","median_delay_days"))+" |")
    mo.md("\n".join(_lines))
    return

if __name__=="__main__":
    app.run()
