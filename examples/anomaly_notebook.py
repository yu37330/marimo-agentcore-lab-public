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
    _root = Path(__file__).resolve().parent
    _data = (_root / "sample.csv").read_bytes()
    _plan = (_root / "plan.json").read_bytes()
    _helper = (_root / "mock_simulator.py").read_bytes()+b"\x00"+(_root / "anomaly_engine.py").read_bytes()+b"\x00"+(_root / "detector_catalog.py").read_bytes()+b"\x00"+(_root / "cusum_detector.py").read_bytes()
    if expected_input is not None and hashlib.sha256(_data+b"\x00"+_plan+b"\x00"+_helper).hexdigest()!=expected_input:
        raise ValueError("Notebook input fingerprint mismatch")
    from detector_catalog import evaluate, DEFAULT_DETECTOR
    _config=json.loads(_plan)
    report=evaluate(_data,_config["dimension"],_config.get("anomaly_detector") or DEFAULT_DETECTOR)
    return (report,)

@app.cell
def _(mo, report):
    _attainment=f"{report['attainment_pct']:.1f}%" if report["attainment_pct"] is not None else "判定不能"
    _focus=report["focus"]
    _label=f"{report['dimension_label']} {_focus['group']}" if _focus else "なし"
    mo.md(f"""# 日次生産異常モニタリング（合成データ）

対象日 **{report['as_of'] or '日付なし'}** ／ 計画達成率 **{_attainment}**

**異常候補 {report['candidate_count']}件** ／ 条件非該当 {report['within_rule_count']}件 ／ 判定不能 {report['not_evaluable_count']}件

優先調査候補：**{_label}**
検知ルール：{report['detector_title']}

{report['rule_text']}
{report['limitation']}""")
    return

@app.cell
def _(mo, pd, px, report):
    _df=pd.DataFrame(report["trend"])
    if not _df.empty:
        _chart=px.line(_df,x="date",y="rate_pct",color="group",markers=True,
                      labels={"date":"観測日","rate_pct":"計画未達率（%）","group":report["dimension_label"]},
                      title="日次計画未達率の推移（各グループの観測値）")
        _chart.update_traces(connectgaps=False)
        _output = _chart
    else:
        _output = mo.md("日付付きの観測データがないため、時系列の判定はできません。")
    _output
    return

@app.cell
def _(mo, report):
    _labels={"candidate":"異常候補","within_rule":"条件非該当","not_evaluable":"判定不能"}
    _fmt=lambda x: "—" if x is None else f"{x:.2f}"
    _score_label="CUSUM (境界5)" if report["detector_id"]=="daily-shortfall-cusum-v1" else "日次スコア"
    _lines=["## 判定根拠","", f"| グループ | 判定 | 当日未達率% | 過去中央値% | 検知境界% | 差 pp | {_score_label} | 有効基準日数 |",
            "|---|---|---:|---:|---:|---:|---:|---:|"]
    for _r in report["breakdown"]:
        _lines.append("| "+" | ".join([_r["group"],_labels[_r["status"]],*[_fmt(_r[k]) for k in ("rate_pct","median_pct","threshold_pct","delta_pp","score")],str(_r["history_count"])])+" |")
    mo.vstack([mo.md("\n".join(_lines)),mo.md("**判定不能の理由**"),*[mo.md(f"- {_r['group']}: {_r['reason']}") for _r in report["breakdown"] if _r["status"]=="not_evaluable"]])
    return

@app.cell
def _(mo, report):
    _lines=["## 異常候補の自動深掘り","","| 集計軸 | グループ | 計画 | 実績 | 正の未達 |","|---|---|---:|---:|---:|"]
    for _r in report["drill_down"]:
        _lines.append(f"| {_r['label']} | {_r['group']} | {_r['plan']} | {_r['actual']} | {_r['positive_gap']} |")
    if not report["drill_down"]:
        _lines.append("| — | 対象なし | — | — | — |")
    mo.vstack([mo.md("\n".join(_lines)),mo.md(f"**次の確認：** {report['next_action']}"),mo.md("品番・レーン等の集計軸は重複する。観測した未達の内訳であり、原因を確定しない。")])
    return

@app.cell
def _(mo, report):
    mo.vstack([mo.md("## 自動分析の記録"),*[mo.md(f"**{s['step']}** — {s['evidence']}") for s in report["trace"]],
               mo.md(report["rule_text"])])
    return

if __name__ == "__main__":
    app.run()
