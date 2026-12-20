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
    # 実行ごとに入力の内容をNotebookのセル署名へ結び付ける。
    expected_input = None  # FACTORY_INPUT_SIGNATURE
    root = Path(__file__).resolve().parent
    data = (root / "sample.csv").read_bytes()
    plan_data = (root / "plan.json").read_bytes()
    helper = (root / "mock_simulator.py").read_bytes()
    actual_input = hashlib.sha256(data+b"\x00"+plan_data+b"\x00"+helper).hexdigest()
    if expected_input is not None and actual_input != expected_input:
        raise ValueError("Notebook input fingerprint mismatch")
    from mock_simulator import load_rows, simulate, levels_for
    rows = load_rows(data)
    settings = json.loads(plan_data)
    dimension = settings["dimension"]
    requested = settings["mock_recovery_pct"]
    levels = levels_for(requested)
    return dimension, levels, requested, rows, simulate

@app.cell
def _(levels, mo, requested):
    recovery = mo.ui.slider(steps=levels, value=requested, show_value=True, label="未達回復率（%）")
    recovery
    return (recovery,)

@app.cell
def _(dimension, recovery, rows, simulate):
    report = simulate(rows, dimension, int(recovery.value))
    return (report,)

@app.cell
def _(mo, report):
    mo.md(f"""# 生産未達回復シミュレーション（モック）

現状 {report['actual']:,} 個 / 計画 {report['planned']:,} 個
未達の {report['recovery_pct']}% を行ごとに回復する仮定：{report['projected']:,} 個（{report['projected_attainment_pct']:.1f}%）

**合成データを使った仮想計算です。** 設備能力・停止時間・歩留まり・工程間依存はモデル化していません。実際の改善効果ではありません。""")
    return

@app.cell
def _(pd, px, report):
    chart_data = pd.DataFrame(report["breakdown"])
    fig = px.bar(chart_data,x="group",y=["actual","projected"],barmode="group",
                 labels={"group":"グループ","value":"数量（個）","variable":"比較"},
                 title="現状と回復シナリオ（モック）")
    fig
    return (fig,)

@app.cell
def _(mo, report):
    header = "| グループ | 計画 | 現状 | 回復 | 改善後 | 残りの正の未達 |"
    lines = [header, "|---|---:|---:|---:|---:|---:|"]
    for item in report["breakdown"]:
        lines.append("| " + " | ".join(str(item[k]) for k in ("group","plan","actual","recovered","projected","remaining_positive_gap")) + " |")
    mo.md("\n".join(lines))
    return

if __name__ == "__main__":
    app.run()
