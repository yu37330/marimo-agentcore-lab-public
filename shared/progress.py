"""ローカル合成PoC用の不変ジョブ記録。BFFとRuntimeは同じ保存先を参照する。"""
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from shared.contracts import ProjectRunRequest, RunRequest
from shared.storage import Store

Stage = Literal["accepted","runtime_started","snapshot_loaded","plan_selected","calculated",
                "exported","verified","published","runtime_returned","completed","failed","interrupted"]
ORDER = {name: n for n, name in enumerate((
    "accepted","runtime_started","snapshot_loaded","plan_selected","calculated","exported",
    "verified","published","runtime_returned","completed","failed","interrupted"), 1)}
TERMINAL = {"completed","failed","interrupted"}
RUNTIME_STAGES = {"snapshot_loaded","plan_selected","calculated","exported","verified","published"}

def now():
    return datetime.now(timezone.utc)

class ProgressClaim(BaseModel):
    project_id: UUID
    request: ProjectRunRequest
    payload: RunRequest
    accepted_at: datetime

class ProgressEvent(BaseModel):
    seq: int
    stage: Stage
    at: datetime

def event(stage: Stage, at=None):
    return ProgressEvent(seq=ORDER[stage], stage=stage, at=at or now())

class ProgressJournal:
    def __init__(self, store: Store, analysis_id: UUID):
        if store.bucket:
            raise ValueError("Progress journal is local-only")
        self.store = store
        self.analysis_id = analysis_id
        self.prefix = f"analysis-jobs/{analysis_id}"

    def claim(self, value: ProgressClaim):
        if value.payload.analysis_id != self.analysis_id or not value.payload.report_progress:
            raise ValueError("Invalid progress claim")
        self.store.put_record(f"{self.prefix}/claim.json", value.model_dump_json().encode())

    def read_claim(self):
        value = ProgressClaim.model_validate_json(
            self.store.read_bytes(f"{self.prefix}/claim.json", max_bytes=32_000))
        if value.payload.analysis_id != self.analysis_id or not value.payload.report_progress:
            raise ValueError("Invalid progress claim")
        return value

    def emit(self, stage: Stage):
        if stage in {"accepted","interrupted"}:
            raise ValueError("Derived events are not written")
        value = event(stage)
        self.store.put_record(
            f"{self.prefix}/events/{value.seq:03d}.json", value.model_dump_json().encode())

    def events(self, claim: ProgressClaim):
        result = [event("accepted", claim.accepted_at)]
        for key in self.store.list_keys(f"{self.prefix}/events/"):
            value = ProgressEvent.model_validate_json(self.store.read_bytes(key, max_bytes=2048))
            if value.seq != ORDER[value.stage] or key != f"{self.prefix}/events/{value.seq:03d}.json":
                raise ValueError("Invalid progress event")
            if value.stage in {"accepted","interrupted"}:
                raise ValueError("Unexpected stored progress event")
            result.append(value)
        return sorted(result, key=lambda item: item.seq)

def runtime_reporter(request: RunRequest, store: Store):
    if not request.report_progress:
        return lambda stage: None
    import os
    if store.bucket or os.environ.get("ARTIFACT_BUCKET") or os.environ.get("AGENT_RUNTIME_ARN") or os.environ.get("AGENT_MODE","demo")!="demo":
        raise ValueError("Progress is available only in local demo mode")
    journal = ProgressJournal(store, request.analysis_id)
    claim = journal.read_claim()
    if claim.payload != request:
        raise ValueError("Progress claim payload mismatch")
    def report(stage):
        if stage not in RUNTIME_STAGES:
            raise ValueError("Unexpected runtime stage")
        journal.emit(stage)
    return report
