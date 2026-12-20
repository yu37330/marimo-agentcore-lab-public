"""ローカル改善実験API。既存調査の改善案IDだけを受け付ける。"""
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Response
from backend.investigations import local_config
from backend.projects import library
from shared.project_library import ProjectLibrary
from shared.improvement_contracts import ImprovementDetail,ImprovementRequest
from shared.improvement_library import ImprovementLibrary

def make_improvement_router():
    router=APIRouter(prefix="/api/projects/{project_id}/investigations/{investigation_id}/improvements/{improvement_id}",
        tags=["improvements"],dependencies=[Depends(local_config)])
    def call(repo,method,*args):
        if repo.store.bucket:raise HTTPException(503,"Improvement Studio is local synthetic-only")
        try:return getattr(ImprovementLibrary(repo),method)(*args)
        except FileNotFoundError as exc:raise HTTPException(404,"Improvement proposal or source not found") from exc
        except (ValueError,FileExistsError) as exc:raise HTTPException(409,str(exc)) from exc

    @router.get("",response_model=ImprovementDetail)
    def detail(project_id:UUID,investigation_id:UUID,improvement_id:UUID,response:Response,repo:ProjectLibrary=Depends(library)):
        response.headers["Cache-Control"]="no-store"
        return call(repo,"detail",project_id,investigation_id,improvement_id)

    @router.post("/events",response_model=ImprovementDetail,status_code=201)
    def append(project_id:UUID,investigation_id:UUID,improvement_id:UUID,request:ImprovementRequest,response:Response,repo:ProjectLibrary=Depends(library)):
        response.headers["Cache-Control"]="no-store"
        return call(repo,"append",project_id,investigation_id,improvement_id,request)
    return router
