"""PDCAの状態を追記イベントから復元する。"""
from dataclasses import dataclass
from hashlib import sha256
from shared.improvement_contracts import ImprovementEvent,Design,Review,Compare,Choose,Trial,Evaluate,Reflect

@dataclass
class State:
    phase:str="draft"
    plan:ImprovementEvent|None=None
    approval:ImprovementEvent|None=None
    comparison:ImprovementEvent|None=None
    decision:ImprovementEvent|None=None
    trial:ImprovementEvent|None=None
    outcome:ImprovementEvent|None=None

def state_for(events):
    s=State()
    for e in events:
        a=e.action
        if (isinstance(a,Design)!=(e.plan is not None) or isinstance(a,Compare)!=(e.comparison is not None)
            or isinstance(a,Evaluate)!=(e.outcome is not None)):
            raise ValueError("Unexpected result payload")
        if isinstance(a,Design):
            if s.phase not in ("draft","planned","approved","rejected","compared","held","reviewed"):
                raise ValueError("Finish current demo trial and review first")
            p=e.plan
            if (p.design!=a or p.supersedes!=(s.plan.event_id if s.plan else None)
                or p.source_data_sha256!=e.source_data_sha256 or p.source_proposal_sha256!=e.source_proposal_sha256):
                raise ValueError("Experiment plan provenance mismatch")
            s=State(phase="planned",plan=e)
        elif isinstance(a,Review):
            if s.phase not in ("planned","approved") or a.plan_id!=s.plan.event_id or a.plan_sha256!=s.plan.plan.plan_sha256:
                raise ValueError("Review must match the current plan")
            if s.phase=="approved" and a.decision!="reject":raise ValueError("Already approved")
            s.approval=e;s.phase="approved" if a.decision=="approve" else "rejected"
        elif isinstance(a,Compare):
            if s.phase!="approved" or a.plan_id!=s.plan.event_id or a.approval_id!=s.approval.event_id:
                raise ValueError("Compare the current approved plan only")
            p=s.plan.plan;c=e.comparison
            if (c.plan_sha256!=p.plan_sha256 or c.source_data_sha256!=p.source_data_sha256 or c.recipe_sha256!=p.recipe_sha256
                or c.target_attainment_pct!=p.design.target_attainment_pct or c.dimension!=p.design.dimension or c.equipment!=p.design.equipment
                or [x.recovery_pct for x in c.scenarios]!=[0,*p.design.recovery_pcts]):
                raise ValueError("Scenario provenance mismatch")
            s.comparison=e;s.phase="compared"
        elif isinstance(a,Choose):
            if s.phase!="compared" or a.comparison_id!=s.comparison.event_id:
                raise ValueError("Choose from the current comparison")
            if a.decision=="trial" and a.recovery_pct not in {x.recovery_pct for x in s.comparison.comparison.scenarios if x.recovery_pct>0}:
                raise ValueError("Recovery level not compared")
            s.decision=e;s.phase="selected" if a.decision=="trial" else "held"
        elif isinstance(a,Trial):
            if s.phase!="selected" or a.decision_id!=s.decision.event_id:raise ValueError("Select a demo trial first")
            s.trial=e;s.phase="trial_recorded"
        elif isinstance(a,Evaluate):
            if s.phase!="trial_recorded" or a.trial_id!=s.trial.event_id:raise ValueError("Record the selected demo trial first")
            p=s.plan.plan;o=e.outcome;c=s.comparison.comparison
            selected=next(x for x in c.scenarios if x.recovery_pct==s.decision.action.recovery_pct)
            if (o.plan_sha256!=p.plan_sha256 or o.source_data_sha256!=p.source_data_sha256 or o.recipe_sha256!=p.recipe_sha256
                or o.baseline_date!=c.baseline_date or o.followup_date<=o.baseline_date
                or sha256(o.followup_csv.encode("utf-8")).hexdigest()!=o.followup_sha256
                or o.equipment!=c.equipment or o.dimension!=c.dimension or o.target_attainment_pct!=c.target_attainment_pct
                or o.planned!=selected.planned or o.baseline_actual!=selected.baseline or o.projected_actual!=selected.projected
                or o.target_met!=(100*o.followup_actual>=o.target_attainment_pct*o.planned)):
                raise ValueError("Outcome provenance mismatch")
            s.outcome=e;s.phase="evaluated"
        elif isinstance(a,Reflect):
            if s.phase!="evaluated" or a.outcome_id!=s.outcome.event_id:raise ValueError("Review the current outcome")
            if a.decision=="candidate" and not s.outcome.outcome.target_met:
                raise ValueError("Unmet goal: revise or collect more data")
            s.phase="reviewed"
    return s
