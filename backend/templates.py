"""固定レシピの登録・レビュー・再実行を既存プロジェクトAPIへ追加。"""
from uuid import UUID,uuid4
from fastapi import APIRouter,Depends,HTTPException
from starlette.concurrency import run_in_threadpool
from backend.projects import library
from shared.project_library import ProjectLibrary
from shared.template_library import (TemplateLibrary,TemplateCreate,TemplateEntry,ApproveRequest,
    TemplateRunRequest,require_local)
from shared.contracts import RunRequest,RunRecord,ProjectRunRequest,RevisionLineage
from shared.storage import PUBLIC_VIEWS

def make_template_router(execute_run,public_result):
    router=APIRouter(prefix="/api/projects/{project_id}/templates",tags=["templates"])
    def catalog(repo):
        try:return TemplateLibrary(repo)
        except ValueError as exc:raise HTTPException(503,"Local template lab unavailable") from exc

    @router.get("",response_model=list[TemplateEntry])
    def list_templates(project_id: UUID,repo: ProjectLibrary=Depends(library)):
        try:return catalog(repo).list(project_id)
        except FileNotFoundError as exc:raise HTTPException(404,"Project not found") from exc

    @router.post("",response_model=TemplateEntry,status_code=201)
    def create(project_id: UUID,request: TemplateCreate,repo: ProjectLibrary=Depends(library)):
        try:return catalog(repo).create(project_id,request)
        except FileNotFoundError as exc:raise HTTPException(404,"Source or template not found") from exc
        except ValueError as exc:raise HTTPException(409,str(exc)) from exc

    @router.post("/{template_id}/approve",response_model=TemplateEntry)
    def approve(project_id: UUID,template_id: UUID,request: ApproveRequest,repo: ProjectLibrary=Depends(library)):
        try:return catalog(repo).approve(project_id,template_id,request)
        except FileNotFoundError as exc:raise HTTPException(404,"Template not found") from exc
        except (ValueError,FileExistsError) as exc:raise HTTPException(409,str(exc)) from exc

    @router.post("/{template_id}/runs",response_model=RunRecord,status_code=201)
    async def execute(project_id: UUID,template_id: UUID,request: TemplateRunRequest,repo: ProjectLibrary=Depends(library)):
        try:
            version=await run_in_threadpool(catalog(repo).executable,project_id,template_id)
            parent=await run_in_threadpool(repo.run,project_id,request.parent_analysis_id)
        except FileNotFoundError as exc:raise HTTPException(404,"Template or target run not found") from exc
        except ValueError as exc:raise HTTPException(409,str(exc)) from exc
        if not parent.result.plan or parent.result.plan.kind!="measurement_research" or not parent.result.data_sha256:
            raise HTTPException(409,"Select a measurement snapshot")
        prompt=f"承認済みテンプレート：設備{version.focus}の不良率推移"
        payload=RunRequest(analysis_id=uuid4(),prompt=prompt,parent_analysis_id=parent.analysis_id,
            expected_data_sha256=parent.result.data_sha256,quality_focus=version.focus,expected_recipe_sha256=version.recipe_sha256)
        result=await execute_run(payload)
        if (result.analysis_id!=payload.analysis_id or result.mode!="demo" or not result.plan or
                result.plan.kind!="measurement_research" or result.plan.quality_focus!=version.focus or
                result.recipe_sha256!=version.recipe_sha256 or result.data_sha256!=parent.result.data_sha256 or
                set(result.artifacts)!=PUBLIC_VIEWS):
            raise HTTPException(502,"Template runtime provenance mismatch")
        lineage=RevisionLineage(source="template",template_id=template_id)
        record=await run_in_threadpool(repo.record_run,project_id,ProjectRunRequest(prompt=prompt,parent_analysis_id=parent.analysis_id),result,lineage=lineage)
        return record.model_copy(update={"result":public_result(record.result)})
    return router
