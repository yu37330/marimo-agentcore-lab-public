import marimo

__generated_with = "0.25.2"
app = marimo.App(width="medium")

@app.cell
def _():
    import hashlib
    from pathlib import Path
    import marimo as mo
    import pandas as pd
    import plotly.express as px
    return Path, hashlib, mo, pd, px

@app.cell
def _(Path, hashlib):
    expected_input = None  # FACTORY_INPUT_SIGNATURE
    _root=Path(__file__).resolve().parent
    _data=(_root/"measurements.json").read_bytes()
    _plan=(_root/"plan.json").read_bytes()
    _helper=b"\x00".join((_root/name).read_bytes() for name in ("measurement_contracts.py","measurement_engine.py","lens_revision_engine.py"))
    if expected_input is not None and hashlib.sha256(_data+b"\x00"+_plan+b"\x00"+_helper).hexdigest()!=expected_input:
        raise ValueError("Notebook input fingerprint mismatch")
    from measurement_engine import research_measurements
    from lens_revision_engine import revise_report
    base_report=research_measurements(_data)
    return base_report, revise_report

@app.cell
def _(base_report, mo, pd, px, revise_report):
    focus_equipment = None  # FACTORY_LENS_FOCUS
    report = revise_report(base_report, focus_equipment)
    if focus_equipment is None:
        quality_chart = px.bar(pd.DataFrame(report["breakdown"]), x="equipment", y=["baseline_value", "current_value", "limit"], barmode="group", title="設備別 不良率比較（%）")
    else:
        quality_chart = px.line(pd.DataFrame(report["quality_trend"]), x="day", y=["defect_pct", "baseline_pct", "ucl_pct"], markers=True, title=f"設備{focus_equipment} 不良率の推移（%）")
    mo.vstack([mo.md("## 品質の比較 / 選択から追加分析"), quality_chart, mo.md(report["limitation"])])
    return focus_equipment, quality_chart, report

@app.cell
def _(mo, report):
    _focus=report["focus"] or "全設備"
    _lines=[f"## 分析根拠 — {_focus}","","| 設備 | 過去不良率% | 当日不良率% | 上側限界% | 判定 |","|---|---:|---:|---:|---|"]
    for _r in report["breakdown"]:
        _lines.append(f"| {_r['equipment']} | {_r['baseline_value']} | {_r['current_value']} | {_r['limit']} | {_r['status']} |")
    mo.md("\n".join(_lines))
    return

if __name__=="__main__":
    app.run()
