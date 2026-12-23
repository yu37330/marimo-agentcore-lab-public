"""共同分析の入力・保存形式。既存RunRecordとは独立した追記型の業務記録。"""
from datetime import datetime
from hashlib import sha256
import json
from typing import Annotated,Literal
from uuid import UUID
from pydantic import BaseModel,ConfigDict,Field,JsonValue,StringConstraints,model_validator
from shared.contracts import Title,Prompt,Digest,EquipmentFocus

MAX_EVENTS=80
DatasetKind=Literal["production","measurements"]
Method=Literal["profile","production_summary","production_research","recovery","quality","cycle","sensor"]
Verdict=Literal["supports","refutes","inconclusive"]
Dimension=Literal["equipment","product","lane"]
Text=Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=2000)]
EvidenceIDs=Annotated[list[UUID],Field(min_length=1,max_length=12)]

class StrictModel(BaseModel):
    model_config=ConfigDict(extra="forbid")

class InvestigationCreate(StrictModel):
    source_analysis_id: UUID
    title: Title
    objective: Text
    target_kpi: Title

class DatasetContext(StrictModel):
    source_analysis_id: UUID
    kind: DatasetKind
    data_sha256: Digest
    as_of: str
    records: dict[str,int]
    fields: list[str]
    unavailable: list[str]
    synthetic_only: Literal[True]=True

class Investigation(InvestigationCreate):
    investigation_id: UUID
    project_id: UUID
    created_at: datetime
    dataset: DatasetContext

class Note(StrictModel):
    kind: Literal["note"]
    text: Text

class Hypothesis(StrictModel):
    kind: Literal["hypothesis"]
    statement: Text
    test_plan: Text

class Analyze(StrictModel):
    kind: Literal["analyze"]
    question: Text
    method: Method
    hypothesis_id: UUID|None=None
    equipment: EquipmentFocus|None=None
    dimension: Dimension|None=None
    recovery_pct: Annotated[int,Field(strict=True,ge=0,le=100)]|None=None

    @model_validator(mode="after")
    def check_parameters(self):
        production=self.method in ("production_summary","production_research","recovery")
        measurement=self.method in ("quality","cycle","sensor")
        if production!=(self.dimension is not None):
            raise ValueError("Production analysis requires a grouping dimension")
        if not measurement and self.equipment is not None:
            raise ValueError("Equipment filter is for measurement methods only")
        if (self.method=="recovery")!=(self.recovery_pct is not None):
            raise ValueError("Recovery percentage applies only to recovery")
        return self

class AttachRun(StrictModel):
    kind: Literal["attach_run"]
    analysis_id: UUID
    question: Text
    hypothesis_id: UUID|None=None

class ExplorationSpec(StrictModel):
    kind: Literal["bar","line","scatter"]
    x: Annotated[str,StringConstraints(min_length=1,max_length=40)]
    y: Annotated[str,StringConstraints(min_length=1,max_length=40)]
    agg: Literal["sum","mean","min","max","p95","ratio","count",""]
    split: Annotated[str,StringConstraints(max_length=40)]=""
    filters: Annotated[dict[Annotated[str,StringConstraints(min_length=1,max_length=40)],Annotated[str,StringConstraints(max_length=80)]],Field(max_length=8)]=Field(default_factory=dict)

class AttachExploration(StrictModel):
    kind: Literal["attach_exploration"]
    analysis_id: UUID
    data_sha256: Digest
    table: Literal["production","quality","cycles","sensors"]
    spec: ExplorationSpec
    question: Text
    hypothesis_id: UUID|None=None

class ProposeFromExploration(StrictModel):
    kind: Literal["propose_from_exploration"]
    evidence_id: UUID
    question: Text
    hypothesis_id: UUID|None=None

class Assessment(StrictModel):
    kind: Literal["assessment"]
    hypothesis_id: UUID
    evidence_ids: EvidenceIDs
    verdict: Verdict
    reason: Text

class Improvement(StrictModel):
    kind: Literal["improvement"]
    proposal: Text
    target_kpi: Title
    evaluation_plan: Text
    evidence_ids: EvidenceIDs
    rationale: Text

class Propose(StrictModel):
    kind: Literal["propose"]
    question: Text
    hypothesis_id: UUID|None=None

class ReviseProposal(StrictModel):
    kind: Literal["revise_proposal"]
    proposal_id: UUID
    analysis: Analyze
    reason: Text

class ReviewProposal(StrictModel):
    kind: Literal["review_proposal"]
    proposal_id: UUID
    plan_sha256: Digest
    decision: Literal["approve","reject"]
    reason: Text

class IterationRequest(StrictModel):
    command_id: UUID
    expected_revision: Annotated[int,Field(strict=True,ge=0,le=MAX_EVENTS)]
    proposal_id: UUID
    approval_id: UUID

def canonical_sha256(data):
    return sha256(json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")).hexdigest()

class PlanProposal(StrictModel):
    analysis: Analyze
    rationale: Text
    data_sha256: Digest
    recipe_sha256: Digest
    parent_notebook_id: UUID|None=None
    supersedes: UUID|None=None
    plan_sha256: Digest

    @model_validator(mode="after")
    def check_digest(self):
        if canonical_sha256(self.model_dump(mode="json",exclude={"plan_sha256"}))!=self.plan_sha256:
            raise ValueError("Plan digest mismatch")
        return self

class NotebookVersion(StrictModel):
    notebook_id: UUID
    parent_notebook_id: UUID|None=None
    data_sha256: Digest
    plan_sha256: Digest
    recipe_sha256: Digest
    source_sha256: Digest
    report_sha256: Digest
    input_signature: Digest
    dashboard_path: str

    @model_validator(mode="after")
    def check_path(self):
        if self.dashboard_path!=f"/artifacts/{self.notebook_id}/dashboard/index.html":
            raise ValueError("Unexpected notebook artifact path")
        return self

# 実行開始と完了はサーバーだけが追記できる。一般のevents APIからは受け付けない。
class IterationStart(StrictModel):
    kind: Literal["iteration_start"]
    proposal_id: UUID
    approval_id: UUID
    hypothesis_id: UUID|None=None

class IterationFinish(StrictModel):
    kind: Literal["iteration_finish"]
    start_id: UUID
    proposal_id: UUID
    hypothesis_id: UUID|None=None
    status: Literal["succeeded","failed"]
    reason: Text

Action=Annotated[Note|Hypothesis|Analyze|AttachRun|AttachExploration|ProposeFromExploration|Assessment|Improvement|Propose|ReviseProposal|ReviewProposal,Field(discriminator="kind")]
StoredAction=Annotated[Note|Hypothesis|Analyze|AttachRun|AttachExploration|ProposeFromExploration|Assessment|Improvement|Propose|ReviseProposal|ReviewProposal|IterationStart|IterationFinish,Field(discriminator="kind")]

class EventRequest(StrictModel):
    command_id: UUID
    expected_revision: Annotated[int,Field(strict=True,ge=0,le=MAX_EVENTS)]
    action: Action

class Evidence(StrictModel):
    kind: Literal["calculated","linked_run"]
    method_id: str
    recipe_sha256: Digest|None=None
    source_analysis_id: UUID
    data_sha256: Digest
    as_of: str
    summary: Text
    columns: list[str]
    rows: list[list[JsonValue]]
    facts: dict[str,JsonValue]
    limitation: Text
    next_check: Text

class InvestigationEvent(StrictModel):
    investigation_id: UUID
    project_id: UUID
    event_id: UUID
    revision: Annotated[int,Field(ge=1,le=MAX_EVENTS)]
    command_id: UUID
    request_sha256: Digest
    created_at: datetime
    action: StoredAction
    # 利用者の入力・モックの応答・計算証拠を区別する。
    actor: Literal["user","system"]="user"
    assistant_mode: Literal["deterministic_mock"]|None=None
    assistant: Text|None=None
    evidence: Evidence|None=None
    proposal: PlanProposal|None=None
    notebook: NotebookVersion|None=None

class InvestigationDetail(StrictModel):
    investigation: Investigation
    revision: int
    events: list[InvestigationEvent]
    iteration_export_available: bool=False
