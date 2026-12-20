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
    return Path,hashlib,json,mo,pd,px

@app.cell
def _(Path,hashlib,json):
    expected_input = None  # FACTORY_INPUT_SIGNATURE
    _root=Path(__file__).resolve().parent
    _data=(_root/"snapshot.bin").read_bytes()
    _config=(_root/"iteration.json").read_bytes()
    _spec=json.loads(_config)
    # 固定のコピー済み実装を使用。承認された構造化条件だけを実行する。
    _helper=b"\x00".join((_root/name).read_bytes() for name in _spec["helpers"])
    if expected_input is None or hashlib.sha256(_data+b"\x00"+_config+b"\x00"+_helper).hexdigest()!=expected_input:
        raise ValueError("Iteration input fingerprint mismatch")
    import sys as _sys
    _sys.path.insert(0,str(_root))
    from shared import investigation_contracts as _contracts
    from examples import investigation_engine as _engine
    if Path(_contracts.__file__).resolve()!=_root/"shared/investigation_contracts.py" or Path(_engine.__file__).resolve()!=_root/"examples/investigation_engine.py":
        raise ValueError("Notebook must use the copied analysis recipe")
    report=_engine.execute(_contracts.DatasetContext.model_validate(_spec["dataset"]),_data,_contracts.Analyze.model_validate(_spec["analysis"])).model_dump(mode="json")
    return (report,)

@app.cell
def _(mo,report):
    mo.md("# 共同分析 — 検証結果（合成データ）\n\n"+report["summary"]+"\n\n対象日："+report["as_of"]+"\n\n"+report["limitation"])
    return

@app.cell
def _(mo,pd,px,report):
    _facts=report["facts"]
    _chart=None
    if _facts.get("quality_trend"):
        _df=pd.DataFrame(_facts["quality_trend"])
        _chart=px.line(_df,x="day",y=["defect_pct","baseline_pct","ucl_pct"],facet_col="equipment",facet_col_wrap=2,markers=True,
            labels={"day":"観測日","value":"不良率（%）","variable":"系列","equipment":"設備"},
            title="品質推移（当日の基準を過去に遡及投影）")
        _chart.update_traces(connectgaps=False)
    elif _facts.get("findings"):
        _df=pd.DataFrame(_facts["findings"])
        _chart=px.bar(_df,x="equipment",y=["baseline_value","current_value","limit"],barmode="group",
            labels={"equipment":"設備","value":report["columns"][2],"variable":"系列"},title="過去基準と当日の比較")
    elif _facts.get("breakdown") and "planned" in _facts and all("group" in r for r in _facts["breakdown"]):
        _df=pd.DataFrame(_facts["breakdown"])
        _ys=["actual","projected"] if "projected" in _df.columns else ["plan","actual"]
        _chart=px.bar(_df,x="group",y=_ys,barmode="group",labels={"group":"集計グループ","value":"個数"},title="生産実績の比較")
    mo.vstack([_chart]) if _chart is not None else mo.md("詳細は以下の証拠表を確認してください。")
    return

@app.cell
def _(mo,report):
    _lines=["## 検証根拠","", "| "+" | ".join(report["columns"])+" |","| "+" | ".join(["---"]*len(report["columns"]))+" |"]
    for _row in report["rows"]:
        _lines.append("| "+" | ".join("—" if v is None else str(v).replace("|","／") for v in _row)+" |")
    mo.vstack([mo.md("\n".join(_lines)),mo.md("## 次の確認\n\n"+report["next_check"])])
    return

if __name__=="__main__":
    app.run()
