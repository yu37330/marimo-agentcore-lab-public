"""ローカル合成データの進捗観測。既存Runを一度だけ実行する。"""
import asyncio
import logging
import os
from contextlib import suppress
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from backend.projects import library, prepare_run, save_run
from shared.contracts import ProjectRunRequest
from shared.progress import ProgressClaim, ProgressJournal, TERMINAL, event, now
from shared.project_library import ProjectLibrary

logger = logging.getLogger(__name__)


def enabled():
    return (os.environ.get("FACTORY_PROGRESS") == "1"
            and not os.environ.get("ARTIFACT_BUCKET")
            and not os.environ.get("AGENT_RUNTIME_ARN")
            and os.environ.get("AGENT_MODE", "demo") == "demo")


def local_guard(request: Request):
    if not enabled() or not request.client or request.client.host not in {"127.0.0.1", "::1"}:
        raise HTTPException(503, "Progress requires opt-in local single-worker demo")
    origin = request.headers.get("origin")
    origins = {"http://127.0.0.1:8000", "http://localhost:8000",
               "http://127.0.0.1:5173", "http://localhost:5173"}
    if request.url.hostname in {"127.0.0.1", "localhost", "::1"}:
        origins.add(str(request.base_url).rstrip("/"))
    if origin and origin not in origins:
        raise HTTPException(403, "Unapproved local origin")


def local_repo(repo: ProjectLibrary):
    if repo.store.bucket:
        raise HTTPException(503, "Progress journal is local-only")


class ProgressManager:
    def __init__(self):
        self.active: dict[UUID, asyncio.Task] = {}

    async def shutdown(self):
        tasks = list(self.active.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self.active.clear()

    async def work(self, repo, journal, claim, measurement, execute_run):
        saved = False
        try:
            journal.emit("runtime_started")
            result = await execute_run(claim.payload)
            if result.analysis_id != journal.analysis_id or result.mode != "demo":
                raise ValueError("Unexpected runtime result")
            journal.emit("runtime_returned")
            await save_run(claim.project_id, claim.request, repo, result, measurement)
            saved = True
            journal.emit("completed")
        except asyncio.CancelledError:
            # Runtime側の停止は保証しない。claimを残し再実行しない。
            raise
        except Exception:
            logger.exception("Analysis progress job failed: %s", journal.analysis_id)
            if not saved:
                with suppress(Exception):
                    journal.emit("failed")
        finally:
            self.active.pop(journal.analysis_id, None)

    def find(self, repo, project_id, job_id):
        journal = ProgressJournal(repo.store, job_id)
        try:
            claim = journal.read_claim()
        except FileNotFoundError as exc:
            raise HTTPException(404, "Analysis job not found") from exc
        if claim.project_id != project_id:
            raise HTTPException(404, "Analysis job not found")
        return journal, claim

    def snapshot(self, repo, journal, claim):
        events = journal.events(claim)
        try:
            record = repo.run(claim.project_id, journal.analysis_id)
        except FileNotFoundError:
            record = None
        if record:
            if (record.result.analysis_id != journal.analysis_id or record.prompt != claim.request.prompt
                    or record.parent_analysis_id != claim.request.parent_analysis_id or record.result.mode != "demo"):
                raise HTTPException(409, "Job record provenance mismatch")
            events = [e for e in events if e.stage != "failed"]
            if events[-1].stage != "completed":
                events.append(event("completed", record.created_at))
            status = "completed"
        elif events[-1].stage == "completed":
            raise HTTPException(409, "Completed job record is missing")
        elif events[-1].stage == "failed":
            status = "failed"
        elif journal.analysis_id not in self.active:
            events.append(event("interrupted"))
            status = "interrupted"
        else:
            status = "running"
        return {"job_id": str(journal.analysis_id), "status": status, "events": events,
                "analysis_id": str(journal.analysis_id) if status == "completed" else None}

    async def start(self, repo, project_id, job_id, request, execute_run):
        if job_id.version != 4:
            raise HTTPException(422, "Job ID must be a UUIDv4")
        journal = ProgressJournal(repo.store, job_id)

        def existing():
            try:
                claim = journal.read_claim()
            except FileNotFoundError:
                return None
            if claim.project_id != project_id:
                raise HTTPException(404, "Analysis job not found")
            if claim.request != request:
                raise HTTPException(409, "Job ID already used for another request")
            return self.snapshot(repo, journal, claim)

        previous = existing()
        if previous is not None:
            return previous
        payload, measurement = await prepare_run(project_id, request, repo, analysis_id=job_id, report_progress=True)
        previous = existing()
        if previous is not None:
            return previous
        if self.active:
            raise HTTPException(409, "Another local progress job is running")
        if any((repo.store.root / name / str(job_id)).exists() for name in ("workspaces", "artifacts")):
            raise HTTPException(409, "Analysis ID already has stored artifacts")
        try:
            repo.run(project_id, job_id)
        except FileNotFoundError:
            pass
        else:
            raise HTTPException(409, "Analysis ID already exists")
        claim = ProgressClaim(project_id=project_id, request=request, payload=payload, accepted_at=now())
        try:
            journal.claim(claim)
        except FileExistsError:
            previous = existing()
            if previous is None:
                raise HTTPException(409, "Job claim unavailable")
            return previous
        self.active[job_id] = asyncio.create_task(self.work(repo, journal, claim, measurement, execute_run))
        return self.snapshot(repo, journal, claim)


manager = ProgressManager()


def make_progress_router(execute_run, service=manager):
    router = APIRouter(tags=["analysis-progress"])

    @router.get("/api/analysis-progress")
    async def capability(request: Request, response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            local_guard(request)
        except HTTPException:
            return {"enabled": False}
        return {"enabled": True}

    @router.post("/api/projects/{project_id}/analysis-jobs/{job_id}", status_code=202,
                 dependencies=[Depends(local_guard)])
    async def start(project_id: UUID, job_id: UUID, body: ProjectRunRequest, response: Response,
                    repo: ProjectLibrary=Depends(library)):
        local_repo(repo)
        response.headers["Cache-Control"] = "no-store"
        return await service.start(repo, project_id, job_id, body, execute_run)

    @router.get("/api/projects/{project_id}/analysis-jobs/{job_id}", dependencies=[Depends(local_guard)])
    async def status(project_id: UUID, job_id: UUID, response: Response, repo: ProjectLibrary=Depends(library)):
        response.headers["Cache-Control"] = "no-store"
        local_repo(repo)
        journal, claim = service.find(repo, project_id, job_id)
        return service.snapshot(repo, journal, claim)

    @router.get("/api/projects/{project_id}/analysis-jobs/{job_id}/events", dependencies=[Depends(local_guard)])
    async def stream(project_id: UUID, job_id: UUID, request: Request,
                     last_event_id: int=Header(default=0, alias="Last-Event-ID", ge=0, le=12),
                     repo: ProjectLibrary=Depends(library)):
        local_repo(repo)
        journal, claim = service.find(repo, project_id, job_id)
        service.snapshot(repo, journal, claim)

        async def generate():
            cursor = last_event_id
            ticks = 0
            while not await request.is_disconnected():
                snapshot = service.snapshot(repo, journal, claim)
                for entry in snapshot["events"]:
                    if entry.seq > cursor:
                        yield f"id: {entry.seq}\ndata: {entry.model_dump_json()}\n\n"
                        cursor = entry.seq
                if snapshot["status"] in TERMINAL:
                    return
                ticks += 1
                if ticks % 40 == 0:
                    yield ": heartbeat\n\n"
                await asyncio.sleep(.25)

        return StreamingResponse(generate(), media_type="text/event-stream", headers={
            "Cache-Control": "no-cache, no-store", "X-Accel-Buffering": "no"})
    return router
