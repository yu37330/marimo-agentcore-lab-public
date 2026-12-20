import marimo

__generated_with = "0.25.2"
app = marimo.App(width="medium")

@app.cell
def _():
    import json
    import hashlib
    import io
    from pathlib import Path
    import marimo as mo
    import pandas as pd
    import plotly.express as px
    return Path, hashlib, io, json, mo, pd, px

@app.cell
def _(Path, hashlib, io, json, pd):
    # 合成データのみ。実際の原因を推定するモデルではない。
    expected_input = None  # FACTORY_INPUT_SIGNATURE
    root = Path(__file__).resolve().parent
    data = (root / "sample.csv").read_bytes()
    plan_data = (root / "plan.json").read_bytes()
    actual_input = hashlib.sha256(data+b"\x00"+plan_data+b"\x00").hexdigest()
    if expected_input is not None and actual_input != expected_input:
        raise ValueError("Notebook input fingerprint mismatch")
    df = pd.read_csv(io.BytesIO(data))
    if "date" in df.columns:
        df = df.loc[df["date"] == df["date"].max()].drop(columns=["date"]).copy()
    dimension = json.loads(plan_data)["dimension"]
    df["loss"] = df["plan"] - df["actual"]
    return df, dimension

@app.cell
def _(mo):
    threshold = mo.ui.slider(start=0, stop=40, step=20, value=0, label="最小未達数")
    threshold
    return (threshold,)

@app.cell
def _(df, dimension, threshold):
    filtered = df[df.loss >= threshold.value]
    grouped = filtered.groupby(dimension, as_index=False).agg(
        plan=("plan", "sum"), actual=("actual", "sum"), loss=("loss", "sum")
    )
    grouped = grouped.sort_values("loss", ascending=False)
    return filtered, grouped

@app.cell
def _(df, filtered, grouped, mo):
    total_plan = int(df.plan.sum())
    total_actual = int(df.actual.sum())
    attainment = 100 * total_actual / total_plan
    # PDFとReactは同じNotebookの計算結果を参照する。
    report = {
        "planned": total_plan,
        "actual": total_actual,
        "attainment_pct": round(attainment, 2),
        "filtered_rows": len(filtered),
        "breakdown": grouped.to_dict(orient="records"),
    }
    mo.md(f"""# 生産実績分析（合成データ）

計画 {total_plan:,} 個 / 実績 {total_actual:,} 個 / 達成率 {attainment:.1f}%

しきい値で抽出した未達行数: {len(filtered)} 件。
未達の集計は観測値であり、設備停止などの因果関係を示すものではありません。""")
    return (report,)

@app.cell
def _(dimension, grouped, px):
    fig = px.bar(grouped, x=dimension, y="loss", color="loss", title="集計軸別の生産未達数")
    fig
    return (fig,)

@app.cell
def _(grouped, mo):
    # mo.ui.table は Python コールバックを持つため Prepared 非対応。
    # 集計済みの小さいテーブルは Markdown のポータブル出力とする。
    header = "| " + " | ".join(map(str, grouped.columns)) + " |"
    separator = "| " + " | ".join(["---"] * len(grouped.columns)) + " |"
    rows = ["| " + " | ".join(map(str, row)) + " |" for row in grouped.itertuples(index=False, name=None)]
    mo.md("\n".join([header, separator, *rows]))
    return

if __name__ == "__main__":
    app.run()
