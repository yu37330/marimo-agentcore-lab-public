"""既存FastAPIへ組み込む分析ライブラリ。初期版は単一の共有権限範囲のみ。"""
import os
from collections.abc import Callable
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from starlette.concurrency import run_in_threadpool

from shared.contracts import (
    Bookmark, BookmarkCreate, Project, ProjectCreate, ProjectDetail,
    ProjectRunRequest, RunRecord, RunRequest,
)
from shared.project_library import ProjectLibrary
from shared.storage import Store

def library() -> ProjectLibrary:
    # AWS上では明示的な単一共有スコープと上流認証が前提。ユーザー別権限は未実装。
    if (os.environ.get("ARTIFACT_BUCKET") or os.environ.get("AGENT_RUNTIME_ARN")) and (
        os.environ.get("PROJECT_LIBRARY_SCOPE") != "shared"
    ):
        raise HTTPException(503, "Project library requires an approved shared authorization scope")
    return ProjectLibrary(Store())

async def prepare_run(project_id, request, repo, *, analysis_id=None, report_progress=False):
    # 同期APIと進捗付きAPIで入力・親分析の検証を共通化する。
    try:
        await run_in_threadpool(repo.project, project_id)
        parent = await run_in_threadpool(repo.run, project_id, request.parent_analysis_id) if request.parent_analysis_id else None
    except FileNotFoundError as exc:
        raise HTTPException(404, "Project or parent analysis not found") from exc
    if parent and not parent.result.data_sha256:
        raise HTTPException(409, "Parent snapshot provenance is unavailable")
    measurement = request.dataset=="measurements" or bool(parent and parent.result.plan and parent.result.plan.kind=="measurement_research")
    if measurement and (os.environ.get("ARTIFACT_BUCKET") or os.environ.get("AGENT_RUNTIME_ARN") or repo.store.bucket):
        raise HTTPException(503,"Measurement research is local synthetic-only")
    payload = RunRequest(
        prompt=request.prompt, analysis_id=analysis_id or uuid4(),dataset=request.dataset,
        parent_analysis_id=request.parent_analysis_id,
        expected_data_sha256=parent.result.data_sha256 if parent else None,
        report_progress=report_progress,
    )
    return payload, measurement

async def save_run(project_id, request, repo, result, measurement):
    if measurement and (result.plan is None or result.plan.kind!="measurement_research" or result.plan.quality_focus is not None or result.mode!="demo"):
        raise HTTPException(502,"Measurement runtime returned an unexpected plan")
    try:
        return await run_in_threadpool(repo.record_run, project_id, request, result)
    except ValueError as exc:
        raise HTTPException(502, "Runtime provenance validation failed") from exc

def make_router(execute_run: Callable, public_result: Callable) -> APIRouter:
    router = APIRouter(prefix="/api/projects", tags=["projects"])

    def presented(record: RunRecord):
        return record.model_copy(update={"result": public_result(record.result)})

    @router.post("", response_model=Project, status_code=201)
    def create(request: ProjectCreate, repo: ProjectLibrary = Depends(library)):
        return repo.create(request.title)

    @router.get("", response_model=list[Project])
    def list_projects(repo: ProjectLibrary = Depends(library)):
        return repo.projects()

    @router.get("/{project_id}", response_model=ProjectDetail)
    def detail(project_id: UUID, repo: ProjectLibrary = Depends(library)):
        try:
            project = repo.detail(project_id)
        except FileNotFoundError as exc:
            raise HTTPException(404, "Project not found") from exc
        return project.model_copy(update={"runs": [presented(record) for record in project.runs]})

    @router.post("/{project_id}/runs", response_model=RunRecord, status_code=201)
    async def run(project_id: UUID, request: ProjectRunRequest, repo: ProjectLibrary = Depends(library)):
        payload, measurement = await prepare_run(project_id, request, repo)
        result = await execute_run(payload)
        return presented(await save_run(project_id, request, repo, result, measurement))

    @router.post("/{project_id}/bookmarks", response_model=Bookmark, status_code=201)
    def save(project_id: UUID, request: BookmarkCreate, repo: ProjectLibrary = Depends(library)):
        try:
            return repo.bookmark(project_id, request)
        except FileNotFoundError as exc:
            raise HTTPException(404, "Project or analysis not found") from exc
        except ValueError as exc:
            raise HTTPException(409, "View is unavailable") from exc

    return router
