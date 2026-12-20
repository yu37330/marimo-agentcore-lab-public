"""固定合成データの改善案比較。実施効果の推定ではない。"""
from hashlib import sha256
from pathlib import Path
from shared.investigation_contracts import canonical_sha256
from shared.improvement_contracts import (ExperimentPlan,ComparisonResult,Scenario,GroupResult,OutcomeResult,OutcomeGroup)
from examples.mock_simulator import load_history_rows,load_rows,simulate,describe

ROOT=Path(__file__).resolve().parents[1]
FILES=("examples/improvement_engine.py","examples/improvement_followup.csv","examples/mock_simulator.py",
    "examples/investigation_engine.py","examples/history_fixture.py","examples/sample.csv",
    "shared/improvement_contracts.py","shared/improvement_library.py","shared/improvement_state.py","pyproject.toml","uv.lock")

def recipe_digest():
    h=sha256(b"improvement-pdca-v1\0")
    for name in FILES:
        h.update(name.encode()+b"\0"+(ROOT/name).read_text(encoding="utf-8").encode()+b"\0")
    return h.hexdigest()

def plan_for(design,source_digest,proposal_digest,previous=None):
    fields={"design":design.model_dump(mode="json"),"source_data_sha256":source_digest,
        "source_proposal_sha256":proposal_digest,"recipe_sha256":recipe_digest(),
        "supersedes":str(previous) if previous else None}
    return ExperimentPlan(**fields,plan_sha256=canonical_sha256(fields))

def scope(data,design):
    rows=load_rows(data)
    if design.equipment:rows=[r for r in rows if r["equipment"]==design.equipment]
    if not rows or sum(r["plan"] for r in rows)<=0:raise ValueError("No positive plan in selected scope")
    return rows

def verify_input(ctx,data,plan):
    if ctx.kind!="production" or sha256(data).hexdigest()!=plan.source_data_sha256 or ctx.data_sha256!=plan.source_data_sha256:
        raise ValueError("Production snapshot mismatch")
    if recipe_digest()!=plan.recipe_sha256:
        raise ValueError("Experiment recipe changed; create and approve a new plan")

def compare(ctx,data,plan):
    verify_input(ctx,data,plan)
    d=plan.design;rows=scope(data,d);scenarios=[]
    for pct in [0,*d.recovery_pcts]:
        r=simulate(rows,d.dimension,pct)
        groups=[GroupResult(group=g["group"],planned=g["plan"],baseline=g["actual"],projected=g["projected"],
            recovered=g["recovered"],remaining_positive_gap=g["remaining_positive_gap"]) for g in r["breakdown"]]
        scenarios.append(Scenario(recovery_pct=pct,planned=r["planned"],baseline=r["actual"],projected=r["projected"],
            recovered=r["recovered"],remaining_positive_gap=r["remaining_positive_gap"],attainment_pct=r["projected_attainment_pct"],
            target_met=100*r["projected"]>=d.target_attainment_pct*r["planned"],groups=groups))
    return ComparisonResult(model="mock-shortfall-recovery-v1",plan_sha256=plan.plan_sha256,source_data_sha256=ctx.data_sha256,
        recipe_sha256=plan.recipe_sha256,baseline_date=ctx.as_of,equipment=d.equipment,dimension=d.dimension,
        target_attainment_pct=d.target_attainment_pct,scenarios=scenarios,
        limitation="各行の正の未達を指定割合で回復する仮定。0%は基準。施策の因果効果・費用・実行可能性・納期を評価するモデルではない。最大回復率を最適施策とはみなさない。")

def followup_bytes():
    # 選択したシナリオから生成しない、固定の翌日合成観測。実工場のデータではない。
    return (ROOT/"examples/improvement_followup.csv").read_text(encoding="utf-8").encode("utf-8")

def validate_pair(before,after):
    def index(rows):
        result={}
        for r in rows:
            key=tuple(r[k] for k in ("equipment","product","lane"))
            if key in result:raise ValueError("Duplicate observation key")
            result[key]=r["plan"]
        return result
    if index(before)!=index(after):
        raise ValueError("Before/after requires identical cohort and planned quantities")

def evaluate(ctx,data,plan,comparison,selected_pct):
    verify_input(ctx,data,plan)
    if comparison!=compare(ctx,data,plan):raise ValueError("Comparison result mismatch")
    selected=next((s for s in comparison.scenarios if s.recovery_pct==selected_pct and selected_pct>0),None)
    if selected is None:raise ValueError("Select a compared nonzero level")
    post=followup_bytes();all_after=load_history_rows(post)
    dates={r["date"] for r in all_after}
    if len(dates)!=1 or next(iter(dates))<=ctx.as_of:raise ValueError("Followup must be a distinct later snapshot")
    before_all=load_rows(data);after_all=load_rows(post)
    validate_pair(before_all,after_all)
    d=plan.design;before=scope(data,d);after=scope(post,d)
    b=describe(before,d.dimension);a=describe(after,d.dimension)
    if selected.planned!=b["planned"] or selected.baseline!=b["actual"] or a["planned"]!=b["planned"]:
        raise ValueError("Comparison cohort mismatch")
    grouped={x["group"]:x for x in a["breakdown"]}
    groups=[OutcomeGroup(group=x["group"],planned=x["plan"],baseline_actual=x["actual"],
        followup_actual=grouped[x["group"]]["actual"],difference=grouped[x["group"]]["actual"]-x["actual"]) for x in b["breakdown"]]
    return OutcomeResult(fixture_id="production-followup-v1",plan_sha256=plan.plan_sha256,source_data_sha256=ctx.data_sha256,
        recipe_sha256=plan.recipe_sha256,followup_sha256=sha256(post).hexdigest(),followup_csv=post.decode("utf-8"),
        baseline_date=ctx.as_of,followup_date=next(iter(dates)),equipment=d.equipment,dimension=d.dimension,planned=b["planned"],
        baseline_actual=b["actual"],projected_actual=selected.projected,followup_actual=a["actual"],
        baseline_attainment_pct=b["attainment_pct"],projected_attainment_pct=selected.attainment_pct,followup_attainment_pct=a["attainment_pct"],
        change_pp=round(100*(a["actual"]-b["actual"])/b["planned"],2),actual_difference=a["actual"]-b["actual"],
        difference_from_projection=a["actual"]-selected.projected,target_attainment_pct=d.target_attainment_pct,
        target_met=100*a["actual"]>=d.target_attainment_pct*b["planned"],groups=groups,
        limitation="翌日の固定合成観測との記述比較。選択した回復率と無関係な教材用データで、実施結果・因果効果・モデル精度の証明ではない。目標達成は丸め前の比率で判定する。")
