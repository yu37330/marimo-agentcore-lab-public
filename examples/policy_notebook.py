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
        "mock_simulator.py","anomaly_engine.py","cusum_detector.py","detector_catalog.py",
        "detector_benchmark.py","hybrid_detector.py","alert_lifecycle.py","policy_benchmark.py"))
    if expected_input is not None and hashlib.sha256(_data+b"\x00"+_config+b"\x00"+_helper).hexdigest()!=expected_input:
        raise ValueError("Policy benchmark input fingerprint mismatch")
    from policy_benchmark import benchmark
    report,_predictions=benchmark(json.loads(_data),json.loads(_config))
    return (report,)

@app.cell
def _(mo,report):
    mo.md(f"""# Alert Policy Lab — ハイブリッド検知と状態管理

**{report['case_count']}合成ケース** ／ 選定用 {report['selection_cases']}、未使用seed評価 {report['heldout_cases']}

選定された実験候補：**{report['selection_candidate']}**

CUSUMの追加条件は当日悪化幅 {report['gate_pp']} pp 以上。解除には {report['recovery_days']} 暦日連続の判定可能な条件非該当が必要。

{report['interpretation']}

{report['limitations']}""")
    return

@app.cell
def _(pd,px,report):
    _df=pd.DataFrame(report["heldout"])
    _fig=px.bar(_df,x="method",y=["recall_pct","precision_pct","coverage_pct"],
        barmode="group",labels={"method":"検知手法","value":"比率（%）","variable":"指標"},
        title="未使用seed — 日次検知性能の比較")
    _fig.update_yaxes(range=[0,100])
    _fig
    return

@app.cell
def _(mo,report):
    _fmt=lambda v:"—" if v is None else str(v)
    _lines=["## 日次検知の評価"]
    for _key,_title in (("calibration","選定用"),("heldout","未使用seed")):
        _lines+=["",f"### {_title}","","| 手法 | 判定可能% | Precision% | Recall% | FPR% | エピソード検知% | 遅れ中央値(日) | 仮定損失 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|"]
        for _r in report[_key]:
            _lines.append("| "+" | ".join(_fmt(_r[k]) for k in ("method","coverage_pct","precision_pct","recall_pct","fpr_pct","episode_recall_pct","median_delay_days","loss"))+" |")
    _lines+=["","Recallは陽性の判定不能も分母に含める。FPRは判定可能な陰性のみ。仮定損失 = FP + 3×(FN + 陽性判定不能) + 陰性判定不能。"]
    mo.md("\n".join(_lines))
    return

@app.cell
def _(mo,report):
    _lines=["## アラート状態の評価（未使用seed）","","| 手法 | 新規open | 誤open | 継続候補 | 解除 | 陽性中の解除 | 終了時open | 通知エピソード検知% | 遅れ(日) |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for _r in report["lifecycle"]:
        _lines.append("| "+" | ".join("—" if _r[k] is None else str(_r[k]) for k in (
            "method","open_events","false_opens","ongoing_candidates","recoveries","premature_recoveries",
            "open_at_end","notification_episode_recall_pct","notification_delay_days"))+" |")
    _lines+=["","通知は送信せず、openを通知候補として数える。解除は検知ルールの解除であり、実際の回復確認ではない。"]
    mo.md("\n".join(_lines))
    return

@app.cell
def _(mo,report):
    _event={"inactive":"未発生","opened":"発生","ongoing":"継続","recovery_pending":"解除確認中",
        "recovered":"解除","unknown_open":"判定不能・open維持","unknown_closed":"判定不能"}
    _status={"candidate":"候補","within_rule":"非該当","not_evaluable":"判定不能"}
    _lines=[f"## 状態遷移の例 — {report['timeline_case']}","","| 対象日 | 合成正解 | MAD | CUSUM | Hybrid Gate | 状態遷移 | Open |",
        "|---|---|---|---|---|---|---|"]
    for _r in report["timeline"]:
        _lines.append(f"| {_r['date']} | {'悪化' if _r['label'] else '基準'} | {_status.get(_r['MAD'],'—')} | {_status.get(_r['CUSUM'],'—')} | {_status[_r['decision']]} | {_event[_r['event']]} | {'Yes' if _r['active'] else 'No'} |")
    _lines+=["","正解ラベルは評価側にのみ使用。状態遷移には渡さない。"]
    mo.md("\n".join(_lines))
    return

@app.cell
def _(mo,report):
    _lines=["## シナリオ別の比較","","| シナリオ | 手法 | Recall% | FP | 判定不能 | 仮定損失 | 新規open | 誤open | 陽性中の解除 | 切替日数 |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for _r in report["scenarios"]:
        _lines.append("| "+" | ".join("—" if _r[k] is None else str(_r[k]) for k in ("scenario","method","recall_pct",
            "false_positive","unknown","loss","open_events","false_opens","premature_recoveries","fallback_days"))+" |")
    mo.md("\n".join(_lines))
    return

if __name__=="__main__":
    app.run()
