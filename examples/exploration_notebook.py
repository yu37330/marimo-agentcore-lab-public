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
    _helper = (_root / "mock_simulator.py").read_bytes()+b"\x00"+(_root / "exploration_engine.py").read_bytes()
    if expected_input is not None and hashlib.sha256(_data+b"\x00"+_plan+b"\x00"+_helper).hexdigest()!=expected_input:
        raise ValueError("Notebook input fingerprint mismatch")
    from mock_simulator import load_rows
    from exploration_engine import explore
    rows=load_rows(_data)
    preferred=json.loads(_plan)["dimension"]
    return explore, preferred, rows

@app.cell
def _(explore, preferred, rows):
    report=explore(rows,preferred)
    return (report,)

@app.cell
def _(mo, report):
    _focus=report["focus"]
    _focus_text=f"{_focus['label']} {_focus['top_group']}（正の未達 {_focus['gap']}個）" if _focus else "追加探索対象なし"
    mo.md(f"""# 自動探索レポート（モック）

計画 **{report['planned']:,}個** ／ 実績 **{report['actual']:,}個** ／ 達成率 **{report['attainment_pct']:.1f}%**

優先調査候補：**{_focus_text}**

次の確認：{report['next_action']}

{report['limitation']}""")
    return

@app.cell
def _(pd, px, report):
    _df=pd.DataFrame(report["breakdown"])
    fig=px.bar(_df,x="label",y="share_pct",color="label",text="top_group",
               labels={"label":"集計軸","share_pct":"最大グループの未達集中率（%）"},
               title="探索候補の比較（各軸は重複する）")
    fig.update_yaxes(range=[0,100])
    fig
    return (fig,)

@app.cell
def _(mo, report):
    mo.vstack([mo.md("## 自動探索の履歴"),*[mo.md(f"**{s['step']}. {s['question']}**\n\n{s['evidence']}") for s in report["trace"]]])
    return

@app.cell
def _(mo, report):
    _lines=["## 選択したグループの追加分析","","| 集計軸 | グループ | 計画 | 実績 | 正の未達 |","|---|---|---:|---:|---:|"]
    for _r in report["drill_down"]:
        _lines.append(f"| {_r['label']} | {_r['group']} | {_r['plan']} | {_r['actual']} | {_r['gap']} |")
    if not report["drill_down"]:
        _lines.append("| — | 対象なし | — | — | — |")
    mo.md("\n".join(_lines))
    return

if __name__ == "__main__":
    app.run()
