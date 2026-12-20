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
def _(Path,hashlib):
    expected_input = None  # FACTORY_INPUT_SIGNATURE
    _root=Path(__file__).resolve().parent
    _data=(_root/"measurements.json").read_bytes()
    _plan=(_root/"plan.json").read_bytes()
    _helper=b"\x00".join((_root/name).read_bytes() for name in ("measurement_contracts.py","measurement_engine.py"))
    if expected_input is not None and hashlib.sha256(_data+b"\x00"+_plan+b"\x00"+_helper).hexdigest()!=expected_input:
        raise ValueError("Measurement input fingerprint mismatch")
    from measurement_engine import research_measurements
    report=research_measurements(_data)
    return (report,)

@app.cell
def _(mo,report):
    mo.md(f"""# Measurement Auto Research（合成データ）

対象日 **{report['as_of']}** ／ 設備 **{report['equipment_count']}台**

適用手法 **{report['method_count']}種類** ／ 異常候補 **{report['candidate_count']}件** ／ 判定不能 **{report['not_evaluable_count']}件**

{report['limitation']}""")
    return

@app.cell
def _(mo,report):
    _lines=["## 測定データと手法の選択","","| 入力 | 全観測数 | 過去日数 | 当日数 |","|---|---:|---:|---:|"]
    for _r in report["profile"]:
        _lines.append(f"| {_r['source']} | {_r['records']} | {_r['baseline_days']} | {_r['current_records']} |")
    _lines+=["","| 分析手法 | 適用 | 判定可能 | 候補 |","|---|---|---:|---:|"]
    for _m in report["methods"]:
        _lines.append(f"| {_m['title']} | {'実行' if _m['status']=='executed' else '省略'} | {_m['eligible_groups']} | {_m['candidate_count']} |")
    mo.vstack([mo.md("\n".join(_lines)),*[mo.md(f"**{_m['title']}**：{_m['rule']}") for _m in report["methods"]]])
    return

@app.cell
def _(pd,px,report):
    _df=pd.DataFrame(report["methods"])
    _fig=px.bar(_df,x="title",y=["eligible_groups","candidate_count"],barmode="group",
        labels={"title":"手法","value":"設備数","variable":"結果"},title="データに応じた手法選択と異常候補")
    _fig
    return

@app.cell
def _(mo,pd,px,report):
    _charts=[]
    _quality=pd.DataFrame(report["quality_trend"])
    if not _quality.empty:
        _priority=[r["equipment"] for r in report["breakdown"] if r["method"]=="quality-p-chart-v1" and r["status"]=="candidate"]
        _groups=list(dict.fromkeys(_priority+_quality["equipment"].tolist()))[:8]
        _q=_quality[_quality["equipment"].isin(_groups)]
        _fig=px.line(_q,x="day",y=["defect_pct","ucl_pct","baseline_pct"],facet_col="equipment",facet_col_wrap=2,markers=True,
            labels={"day":"観測日","value":"不良率（%）","variable":"系列","equipment":"設備"},
            title="p管理図：当日の比較基準を過去にも遡及表示（検知履歴ではない）",height=280*((len(_groups)+1)//2))
        _fig.update_traces(connectgaps=False)
        _charts.append(_fig)
    for _method,_title,_unit in (("cycle-tail-v1","サイクル時間の中央値と過去P95","秒"),("sensor-pca-spe-v1","PCA 残差SPE中央値と境界","標準化残差二乗和")):
        _df=pd.DataFrame([r for r in report["breakdown"] if r["method"]==_method and r["status"]!="not_evaluable"])
        if not _df.empty:
            _charts.append(px.bar(_df,x="equipment",y=["baseline_value","current_value","limit"],barmode="group",
                labels={"equipment":"設備","value":_unit,"variable":"系列"},title=_title))
    mo.vstack(_charts) if _charts else mo.md("判定可能な測定値がないため、グラフ生成を省略しました。")
    return

@app.cell
def _(mo,report):
    _labels={"candidate":"異常候補","within_rule":"非該当","not_evaluable":"判定不能"}
    _names={r["method"]:r["title"] for r in report["methods"]}
    _fmt=lambda x:"—" if x is None else f"{x:.4g}"
    _lines=["## 判定根拠（単位は手法ごとに異なる）","","| 手法 | 設備 | 判定 | 過去基準 | 当日 | 境界 | 超過率% | 有効当日数 |","|---|---|---|---:|---:|---:|---:|---:|"]
    for _r in report["breakdown"]:
        _lines.append(f"| {_names[_r['method']]} | {_r['equipment']} | {_labels[_r['status']]} | {_fmt(_r['baseline_value'])} | {_fmt(_r['current_value'])} | {_fmt(_r['limit'])} | {_fmt(_r['tail_pct'])} | {_r['valid_current']} |")
    mo.vstack([mo.md("\n".join(_lines)),*[mo.md(f"- {_names[_r['method']]} / {_r['equipment']}：{_r['reason']}") for _r in report["breakdown"] if _r["status"]=="not_evaluable"]])
    return

@app.cell
def _(mo,report):
    mo.vstack([mo.md("## 候補ごとの追加調査（根拠と次の確認）"),
        *[mo.md(f"**設備 {_r['equipment']} / {_r['method']}**\n\n{_r['finding']}\n\n次の確認：{_r['next_action']}") for _r in report["investigations"]],
        mo.md("候補がなければ追加調査は起動しない。測定種別間のスコア比較・多数決・因果断定はしない。")])
    return

if __name__=="__main__":
    app.run()
