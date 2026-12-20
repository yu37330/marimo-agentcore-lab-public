"""改善案に紐付く、合成データ専用PDCAの契約。調査履歴・実施承認とは分離する。"""
from datetime import datetime
from typing import Annotated,Literal
from uuid import UUID
from pydantic import Field,model_validator
from shared.contracts import Digest,Title,EquipmentFocus
from shared.investigation_contracts import StrictModel,Text,Dimension,Improvement,canonical_sha256

MAX_EVENTS=40
Percent=Annotated[int,Field(strict=True,ge=1,le=100)]
Phase=Literal["draft","planned","approved","rejected","compared","held","selected","trial_recorded","evaluated","reviewed"]

class Design(StrictModel):
    kind: Literal["design"]
    equipment: EquipmentFocus|None=None
    dimension: Dimension="equipment"
    recovery_pcts: Annotated[list[Percent],Field(min_length=2,max_length=5)]
    target_attainment_pct: Percent
    assumptions: Text

    @model_validator(mode="after")
    def check_levels(self):
        if self.recovery_pcts!=sorted(set(self.recovery_pcts)):
            raise ValueError("Recovery levels must be sorted and unique")
        return self

class Review(StrictModel):
    kind: Literal["review"]
    plan_id: UUID
    plan_sha256: Digest
    decision: Literal["approve","reject"]
    reason: Text

class Compare(StrictModel):
    kind: Literal["compare"]
    plan_id: UUID
    approval_id: UUID

class Choose(StrictModel):
    kind: Literal["choose"]
    comparison_id: UUID
    decision: Literal["trial","hold"]
    recovery_pct: Percent|None=None
    reason: Text

    @model_validator(mode="after")
    def check_choice(self):
        if (self.decision=="trial")!=(self.recovery_pct is not None):
            raise ValueError("Trial requires a nonzero compared recovery level")
        return self

class Trial(StrictModel):
    kind: Literal["trial"]
    decision_id: UUID
    owner: Title
    note: Text
    synthetic_only: Literal[True]

class Evaluate(StrictModel):
    kind: Literal["evaluate"]
    trial_id: UUID
    synthetic_only: Literal[True]

class Reflect(StrictModel):
    kind: Literal["reflect"]
    outcome_id: UUID
    decision: Literal["revise","collect_more_data","candidate"]
    lesson: Text
    next_check: Text

Action=Annotated[Design|Review|Compare|Choose|Trial|Evaluate|Reflect,Field(discriminator="kind")]

class ImprovementRequest(StrictModel):
    command_id: UUID
    expected_revision: Annotated[int,Field(strict=True,ge=0,le=MAX_EVENTS)]
    action: Action

class ExperimentPlan(StrictModel):
    design: Design
    source_data_sha256: Digest
    source_proposal_sha256: Digest
    recipe_sha256: Digest
    supersedes: UUID|None=None
    plan_sha256: Digest

    @model_validator(mode="after")
    def check_digest(self):
        if self.plan_sha256!=canonical_sha256(self.model_dump(mode="json",exclude={"plan_sha256"})):
            raise ValueError("Experiment plan digest mismatch")
        return self

class GroupResult(StrictModel):
    group: str
    planned: int
    baseline: int
    projected: int
    recovered: int
    remaining_positive_gap: int

class Scenario(StrictModel):
    recovery_pct: Annotated[int,Field(ge=0,le=100)]
    planned: int
    baseline: int
    projected: int
    recovered: int
    remaining_positive_gap: int
    attainment_pct: float
    target_met: bool
    groups: list[GroupResult]

class ComparisonResult(StrictModel):
    model: Literal["mock-shortfall-recovery-v1"]
    synthetic_only: Literal[True]=True
    plan_sha256: Digest
    source_data_sha256: Digest
    recipe_sha256: Digest
    baseline_date: str
    equipment: EquipmentFocus|None
    dimension: Dimension
    target_attainment_pct: Percent
    scenarios: list[Scenario]
    limitation: Text

class OutcomeGroup(StrictModel):
    group: str
    planned: int
    baseline_actual: int
    followup_actual: int
    difference: int

class OutcomeResult(StrictModel):
    synthetic_only: Literal[True]=True
    fixture_id: Literal["production-followup-v1"]
    plan_sha256: Digest
    source_data_sha256: Digest
    recipe_sha256: Digest
    followup_sha256: Digest
    followup_csv: str
    baseline_date: str
    followup_date: str
    equipment: EquipmentFocus|None
    dimension: Dimension
    planned: int
    baseline_actual: int
    projected_actual: int
    followup_actual: int
    baseline_attainment_pct: float
    projected_attainment_pct: float
    followup_attainment_pct: float
    change_pp: float
    actual_difference: int
    difference_from_projection: int
    target_attainment_pct: Percent
    target_met: bool
    groups: list[OutcomeGroup]
    limitation: Text

class ImprovementEvent(StrictModel):
    project_id: UUID
    investigation_id: UUID
    improvement_id: UUID
    event_id: UUID
    command_id: UUID
    revision: Annotated[int,Field(ge=1,le=MAX_EVENTS)]
    request_sha256: Digest
    source_data_sha256: Digest
    source_proposal_sha256: Digest
    created_at: datetime
    action: Action
    plan: ExperimentPlan|None=None
    comparison: ComparisonResult|None=None
    outcome: OutcomeResult|None=None

class ImprovementDetail(StrictModel):
    project_id: UUID
    investigation_id: UUID
    improvement_id: UUID
    proposal: Improvement
    source_analysis_id: UUID
    source_data_sha256: Digest
    source_date: str
    available: bool
    unavailable_reason: str|None=None
    revision: int
    phase: Phase
    events: list[ImprovementEvent]
