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
    _data=(_root/"sample.csv").read_bytes()
    _plan=(_root/"plan.json").read_bytes()
    _helper=b"\x00".join((_root/name).read_bytes() for name in (
        "mock_simulator.py","anomaly_engine.py","detector_catalog.py","cusum_detector.py","exploration_engine.py","research_engine.py"))
    if expected_input is not None and hashlib.sha256(_data+b"\x00"+_plan+b"\x00"+_helper).hexdigest()!=expected_input:
        raise ValueError("Notebook input fingerprint mismatch")
    from research_engine import research
    report=research(_data,json.loads(_plan)["dimension"])
    return (report,)

@app.cell
def _(mo, report):
    _focus=report["focus"]
    _labels={"anomaly_investigated":"異常候補を深掘り","descriptive_fallback":"記述分析に切替",
             "no_temporal_candidate":"候補なし・調査停止","insufficient_data":"判定不能"}
    _text=f"{_focus['label']} {_focus['group']}（{_focus['basis']}）" if _focus else "なし"
    mo.md(f"""# Auto Research — 製造データの自動調査（モック）

対象日 **{report['as_of'] or '日付なし'}** / 選択軸 **{report['dimension_label']}**

**{_labels[report['decision']]}** / 実行分析 **{report['method_count']}件**

優先調査対象：**{_text}**

次の確認：{report['next_action']}

{report['limitation']}""")
    return

@app.cell
def _(mo, report):
    _p=report["profile"]
    mo.md(f"""## 1. Data Profiling

| 項目 | 結果 |
|---|---:|
| 入力行数 | {_p['rows']} |
| 観測日数 | {_p['observed_days']} |
| 欠測暦日数 | {_p['missing_calendar_days']} |
| 集計グループ数 | {_p['groups']} |
| 計画ゼロ行数 | {_p['zero_plan_rows']} |
| 当日計画 / 実績 | {_p['current_plan']} / {_p['current_actual']} |
| 行別計画の最小 / 中央 / 最大 | {_p['plan_min']} / {_p['plan_median']} / {_p['plan_max']} |
| 行別実績の最小 / 中央 / 最大 | {_p['actual_min']} / {_p['actual_median']} / {_p['actual_max']} |

固定スキーマに対する検証済みの入力を使用します。欠測日をゼロとして補完しません。""")
    return

@app.cell
def _(mo, pd, px, report):
    _df=pd.DataFrame([r for r in report["methods"] if r["method"]!="gap-concentration-v1"])
    _chart=px.bar(_df,x="title",y=["eligible_groups","candidates"],barmode="group",
                  labels={"title":"分析手法","value":"グループ数","variable":"比較"},
                  title="適用可能グループと異常候補の比較")
    _chart
    return

@app.cell
def _(mo, report):
    _status={"candidate":"候補","within_rule":"非該当","not_evaluable":"判定不能","not_run":"未実行"}
    _lines=["## 2. 手法選択と仮説比較","","| 分析手法 | 仮説 | 適用グループ | 実行 | 候補 | 根拠 |",
            "|---|---|---:|---|---|---|"]
    for _m in report["methods"]:
        _lines.append(f"| {_m['title']} | {_m['hypothesis']} | {_m['eligible_groups']} | {'実行' if _m['status']=='executed' else '省略'} | {_m['candidate_groups']} | {_m['reason']} |")
    _lines+=["","## 3. グループごとの判定比較","","| グループ | MAD | CUSUM | 3日連続 |","|---|---|---|---|"]
    for _r in report["comparison"]:
        _lines.append(f"| {_r['group']} | {_status[_r['mad']]} | {_status[_r['cusum']]} | {_status[_r['consecutive']]} |")
    if not report["comparison"]:
        _lines.append("| — | 未実行 | 未実行 | 未実行 |")
    _titles={m["method"]:m["title"] for m in report["methods"]}
    _fmt=lambda x:"—" if x is None else f"{x:.2f}"
    _lines+=["","### 判定値の根拠（スコアの単位は手法で異なる）","",
             "| 手法 | グループ | 当日率% | 基準% | スコア | 有効基準日数 |",
             "|---|---|---:|---:|---:|---:|"]
    for _r in report["evidence"]:
        _lines.append(f"| {_titles[_r['method']]} | {_r['group']} | {_fmt(_r['rate_pct'])} | {_fmt(_r['baseline_pct'])} | {_fmt(_r['score'])} | {_r['history_count']} |")
    mo.md("\n".join(_lines))
    return

@app.cell
def _(mo, report):
    _lines=["## 4. 追加調査と根拠","","| 集計軸 | グループ | 計画 | 実績 | 正の未達 |","|---|---|---:|---:|---:|"]
    for _r in report["drill_down"]:
        _lines.append(f"| {_r['label']} | {_r['group']} | {_r['plan']} | {_r['actual']} | {_r['positive_gap']} |")
    if not report["drill_down"]:
        _lines.append("| — | 対象なし | — | — | — |")
    mo.vstack([mo.md("\n".join(_lines)),mo.md("## 5. 探索の履歴"),
        *[mo.md(f"**{s['decision']}** — {s['evidence']}") for s in report["trace"]],
        mo.md("## 未対応のデータ・手法"),*[mo.md(f"- {r['method']}: {r['reason']}") for r in report["unavailable"]]])
    return

if __name__ == "__main__":
    app.run()
