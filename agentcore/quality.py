"""固定バージョンのPrepared manifestを検証し、不整合なら配信しない。"""
import json
from pathlib import Path
from examples.mock_simulator import levels_for, simulate

def prepared_index(directory: Path, view: str) -> dict:
    root=directory/"_marimo-studio"/"views"/view/"zero-python"
    paths=list(root.glob("*/index.json"))
    if len(paths)!=1:
        raise ValueError("Expected exactly one prepared manifest")
    doc=json.loads(paths[0].read_text(encoding="utf-8"))
    if doc.get("schema")!="marimo-export.export.v1":
        raise ValueError("Unsupported prepared manifest schema")
    return doc

def report_values(doc: dict) -> dict:
    return {
        key:state["outputs"]["value:report"]["value"]
        for key,state in doc["states"].items()
    }

def verify_static_report(work: Path, computed: dict):
    # 単一状態のNotebookに対する公開前の値の照合。
    for view in ("report","dashboard"):
        doc=prepared_index(work/"dist"/view,view)
        values=report_values(doc)
        if len(values)!=1 or values[doc["default_state"]]!=computed:
            raise ValueError(f"Analysis {view} values differ from policy")

def verify_exports(work: Path, selected, rows: list[dict], computed: dict):
    # Notebookが実際に使った計算値と検証済みエンジンを照合する。
    report=prepared_index(work/"dist"/"report","report")
    values=report_values(report)
    actual=values[report["default_state"]]
    if selected.kind=="simulation":
        if actual != computed:
            raise ValueError("PDF source values differ from simulation")
        dashboard=prepared_index(work/"dist"/"dashboard","dashboard")
        reports=report_values(dashboard)
        states={v["recovery_pct"]:v for v in reports.values()}
        levels=levels_for(selected.mock_recovery_pct)
        if sorted(states)!=levels or len(reports)!=len(levels):
            raise ValueError("Prepared simulation states are incomplete")
        if reports[dashboard["default_state"]] != computed:
            raise ValueError("Unexpected default simulation state")
        for pct in levels:
            if states[pct]!=simulate(rows,selected.dimension,pct):
                raise ValueError("Prepared simulation value mismatch")
    elif selected.kind in ("exploration","anomaly","research","measurement_research"):
        verify_static_report(work,computed)
    else:
        breakdown={g[selected.dimension]:{k:g[k] for k in ("plan","actual","loss")} for g in actual["breakdown"]}
        # Notebookの既定しきい値0では負の未達行は除外される。
        # 比較対象を同じフィルターに合わせる。
        included=[r for r in rows if r["plan"]>=r["actual"]]
        if included:
            # 集計された行数とグループ別の和を独立計算する（計画0のみでも安全）。
            expected={}
            for row in included:
                g=expected.setdefault(row[selected.dimension],{"plan":0,"actual":0,"loss":0})
                for k in ("plan","actual"):g[k]+=row[k]
                g["loss"]+=row["plan"]-row["actual"]
        else:
            expected={}
        if (actual["planned"]!=computed["planned"] or actual["actual"]!=computed["actual"] or
            actual["attainment_pct"]!=computed["attainment_pct"] or
            actual["filtered_rows"]!=len(included) or breakdown!=expected):
            raise ValueError("Prepared analysis report differs from input snapshot")
