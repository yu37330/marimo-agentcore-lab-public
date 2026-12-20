"""改善知識は参考資産。実行許可、検証証拠、実際の効果とは分ける。"""
from datetime import datetime
from typing import Annotated,Literal
from uuid import UUID
from pydantic import Field,StringConstraints,model_validator
from shared.contracts import Title,Digest
from shared.investigation_contracts import StrictModel,Text,Improvement,Hypothesis,Assessment,DatasetContext,canonical_sha256
from shared.improvement_contracts import ExperimentPlan,ComparisonResult,Choose,Reflect

MAX_EVENTS=32
Tag=Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=40)]
Status=Literal["draft","approved","rejected","withdrawn"]

class EvidenceReference(StrictModel):
    event_id: UUID
    event_sha256: Digest
    source_analysis_id: UUID
    method_id: str
    evidence_kind: Literal["calculated","linked_run"]
    summary: Text
    limitation: Text
    next_check: Text
    hypothesis_id: UUID|None=None
    notebook_id: UUID|None=None

class HypothesisReference(StrictModel):
    event_id: UUID
    hypothesis: Hypothesis
    assessment_id: UUID|None=None
    assessment: Assessment|None=None

class OutcomeSummary(StrictModel):
    baseline_date: str
    followup_date: str
    followup_sha256: Digest
    planned: int
    baseline_actual: int
    projected_actual: int
    followup_actual: int
    baseline_attainment_pct: float
    projected_attainment_pct: float
    followup_attainment_pct: float
    target_attainment_pct: int
    target_met: bool
    change_pp: float
    difference_from_projection: int
    limitation: Text

class KnowledgeSource(StrictModel):
    project_id: UUID
    investigation_id: UUID
    investigation_title: Title
    objective: Text
    improvement_id: UUID
    reflection_id: UUID
    outcome_id: UUID
    reflection_revision: int
    investigation_prefix_sha256: Digest
    improvement_prefix_sha256: Digest
    dataset: DatasetContext
    proposal: Improvement
    evidence: list[EvidenceReference]
    hypotheses: list[HypothesisReference]
    plan: ExperimentPlan
    comparison: ComparisonResult
    selection: Choose
    outcome: OutcomeSummary
    reflection: Reflect
    synthetic_only: Literal[True]=True
    executable: Literal[False]=False
    source_sha256: Digest

    @model_validator(mode="after")
    def check_digest(self):
        if canonical_sha256(self.model_dump(mode="json",exclude={"source_sha256"}))!=self.source_sha256:
            raise ValueError("Knowledge source digest mismatch")
        return self

class DraftContent(StrictModel):
    title: Title
    tags: Annotated[list[Tag],Field(min_length=1,max_length=8)]
    guidance: Text
    applicability: Text

    @model_validator(mode="after")
    def check_tags(self):
        import unicodedata
        norm=[unicodedata.normalize("NFKC",t).casefold() for t in self.tags]
        if len(norm)!=len(set(norm)):raise ValueError("Duplicate tags")
        return self

class CreateCase(StrictModel):
    command_id: UUID
    reflection_id: UUID
    content: DraftContent

class Revise(StrictModel):
    kind: Literal["revise"]
    content: DraftContent

class Review(StrictModel):
    kind: Literal["review"]
    version_id: UUID
    version_sha256: Digest
    decision: Literal["approve","reject","withdraw"]
    reason: Text
    synthetic_acknowledged: Literal[True]

class ChangeRequest(StrictModel):
    command_id: UUID
    expected_revision: Annotated[int,Field(strict=True,ge=1,le=MAX_EVENTS)]
    action: Annotated[Revise|Review,Field(discriminator="kind")]

class KnowledgeVersion(StrictModel):
    version_id: UUID
    supersedes: UUID|None=None
    source_sha256: Digest
    content: DraftContent
    version_sha256: Digest
    @model_validator(mode="after")
    def check_digest(self):
        if canonical_sha256(self.model_dump(mode="json",exclude={"version_sha256"}))!=self.version_sha256:
            raise ValueError("Knowledge version digest mismatch")
        return self

class KnowledgeEvent(StrictModel):
    case_id: UUID
    event_id: UUID
    command_id: UUID
    request_sha256: Digest
    revision: Annotated[int,Field(ge=1,le=MAX_EVENTS)]
    created_at: datetime
    action: Annotated[Revise|Review,Field(discriminator="kind")]
    version: KnowledgeVersion|None=None

class CaseRoot(StrictModel):
    case_id: UUID
    source: KnowledgeSource
    first_event: KnowledgeEvent

class KnowledgeDetail(StrictModel):
    case_id: UUID
    source: KnowledgeSource
    events: list[KnowledgeEvent]
    current_version: KnowledgeVersion
    approval_id: UUID|None=None
    status: Status
    revision: int

class KnowledgeSummary(StrictModel):
    case_id: UUID
    source_project_id: UUID
    source_investigation_id: UUID
    title: Title
    tags: list[Tag]
    status: Status
    version_id: UUID
    version_sha256: Digest
    revision: int
    target_met: bool
    method_ids: list[str]
    lesson: Text
    synthetic_only: Literal[True]=True
    executable: Literal[False]=False

class ReferenceRequest(StrictModel):
    command_id: UUID
    case_id: UUID
    version_id: UUID
    version_sha256: Digest
    reason: Text
    synthetic_acknowledged: Literal[True]

class KnowledgeReference(StrictModel):
    reference_id: UUID
    project_id: UUID
    investigation_id: UUID
    target_data_sha256: Digest
    case_id: UUID
    version_id: UUID
    version_sha256: Digest
    source_sha256: Digest
    approval_id: UUID
    source_project_id: UUID
    source_investigation_id: UUID
    source_improvement_id: UUID
    source_reflection_id: UUID
    content: DraftContent
    lesson: Text
    next_check: Text
    target_met: bool
    reason: Text
    command_id: UUID
    request_sha256: Digest
    created_at: datetime
    reference_only: Literal[True]=True
    synthetic_only: Literal[True]=True
    executable: Literal[False]=False

class ReferenceEntry(StrictModel):
    record: KnowledgeReference
    current_approval: bool
