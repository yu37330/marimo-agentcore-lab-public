from datetime import date, datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict
from shared.contracts import AnalysisResult, DetectorId, Digest

Dimension=Literal["equipment","product","lane"]

class MonitorRequest(BaseModel):
    model_config=ConfigDict(extra="forbid")
    as_of: date
    detector_id: DetectorId="daily-shortfall-mad-v1"
    dimension: Dimension="equipment"
    render_on_alert: bool=False

class MonitorRecord(BaseModel):
    check_id: UUID
    request: MonitorRequest
    data_sha256: Digest
    created_at: datetime
    finished_at: datetime | None=None
    status: Literal["running","no_candidate","data_insufficient","alert","failed"]="running"
    report: dict | None=None
    investigated: bool=False
    llm_calls: Literal[0]=0
    result: AnalysisResult | None=None
    error: str | None=None
