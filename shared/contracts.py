from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints, model_validator

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Prompt = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Digest = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
ViewName = Literal["dashboard", "report", "slides"]
EquipmentFocus = Literal["A","B","C","D"]
DetectorId = Literal["daily-shortfall-mad-v1", "daily-shortfall-consecutive-v1", "daily-shortfall-cusum-v1"]

class AnalysisRequest(BaseModel):
    prompt: Prompt

class RunRequest(AnalysisRequest):
    analysis_id: UUID
    parent_analysis_id: UUID | None = None
    expected_data_sha256: Digest | None = None
    dataset: Literal["measurements"] | None = None
    quality_focus: EquipmentFocus | None = None
    expected_recipe_sha256: Digest | None = None
    report_progress: bool = False

    @model_validator(mode="after")
    def check_parent(self):
        if (self.parent_analysis_id is None) != (self.expected_data_sha256 is None):
            raise ValueError("Parent analysis and snapshot digest must be supplied together")
        if self.parent_analysis_id is not None and self.dataset is not None:
            raise ValueError("Cannot change dataset when branching")
        if (self.quality_focus is None)!=(self.expected_recipe_sha256 is None):
            raise ValueError("Focus and recipe version must be supplied together")
        if self.quality_focus is not None and self.parent_analysis_id is None:
            raise ValueError("Quality revision requires a parent snapshot")
        if self.parent_analysis_id == self.analysis_id:
            raise ValueError("An analysis cannot be its own parent")
        return self

class AnalysisPlan(BaseModel):
    dimension: Literal["equipment", "product", "lane"] = "equipment"
    kind: Literal["analysis", "simulation", "exploration", "anomaly", "research", "measurement_research", "unsupported"] = "analysis"
    mock_recovery_pct: int | None = Field(default=None, strict=True, ge=0, le=100)
    unsupported_reason: Annotated[str, StringConstraints(max_length=300)] | None = None
    anomaly_detector: DetectorId | None = None
    quality_focus: EquipmentFocus | None = None

    @model_validator(mode="after")
    def check_kind(self):
        if (self.kind == "simulation") != (self.mock_recovery_pct is not None):
            raise ValueError("Recovery is required only for simulation")
        if self.kind == "measurement_research" and self.dimension != "equipment":
            raise ValueError("Measurement research currently supports equipment only")
        if self.kind!="measurement_research" and self.quality_focus is not None:
            raise ValueError("Quality focus applies only to measurement research")
        if self.kind != "anomaly" and self.anomaly_detector is not None:
            raise ValueError("Detector applies only to anomaly plans")
        if (self.kind == "unsupported") != bool(self.unsupported_reason):
            raise ValueError("Unsupported plan requires a reason")
        return self

class AnalysisResult(BaseModel):
    analysis_id: UUID
    summary: str
    artifacts: dict[str, str]
    mode: Literal["demo", "claude"]
    plan: AnalysisPlan | None = None
    data_sha256: Digest | None = None
    recipe_sha256: Digest | None = None

class ProjectCreate(BaseModel):
    title: Title

class Project(BaseModel):
    project_id: UUID
    title: Title
    created_at: datetime

class ProjectRunRequest(AnalysisRequest):
    parent_analysis_id: UUID | None = None
    dataset: Literal["measurements"] | None = None

    @model_validator(mode="after")
    def check_dataset(self):
        if self.parent_analysis_id is not None and self.dataset is not None:
            raise ValueError("Cannot change dataset when branching")
        return self

class RevisionLineage(BaseModel):
    source: Literal["lens_import","template"]
    template_id: UUID | None = None
    lens_request_id: Annotated[str,StringConstraints(min_length=1,max_length=256)] | None = None
    receipt_sha256: Digest | None = None

    @model_validator(mode="after")
    def check_source(self):
        if self.source=="lens_import":
            if self.template_id is not None or not self.lens_request_id or not self.receipt_sha256:
                raise ValueError("Lens lineage requires the local receipt")
        elif self.template_id is None or self.lens_request_id is not None or self.receipt_sha256 is not None:
            raise ValueError("Template lineage requires the version ID")
        return self

class RunOrigin(BaseModel):
    kind: Literal["replay","monitor"]
    source_id: UUID
    source_data_sha256: Digest
    target_as_of: str
    recipe_sha256: Digest

class RunRecord(BaseModel):
    project_id: UUID
    analysis_id: UUID
    parent_analysis_id: UUID | None = None
    prompt: Prompt
    created_at: datetime
    result: AnalysisResult
    lineage: RevisionLineage | None = None
    origin: RunOrigin | None = None

class BookmarkCreate(BaseModel):
    analysis_id: UUID
    view: ViewName
    title: Title

class Bookmark(BookmarkCreate):
    bookmark_id: UUID
    project_id: UUID
    created_at: datetime

class ProjectDetail(BaseModel):
    project: Project
    runs: list[RunRecord]
    bookmarks: list[Bookmark]
