"""ローカル共有知識のレビュー・検索・調査への参考リンク。"""
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Query,Response
from backend.investigations import local_config
from backend.projects import library
from shared.project_library import ProjectLibrary
from shared.knowledge_contracts import CreateCase,ChangeRequest,ReferenceRequest,KnowledgeDetail,KnowledgeSummary,ReferenceEntry
from shared.knowledge_library import KnowledgeLibrary

def make_knowledge_router():
    router=APIRouter(prefix="/api/projects/{project_id}",tags=["knowledge"],dependencies=[Depends(local_config)])
    def call(repo,method,*args):
        if repo.store.bucket:raise HTTPException(503,"Knowledge library is local synthetic-only")
        try:return getattr(KnowledgeLibrary(repo),method)(*args)
        except FileNotFoundError as exc:raise HTTPException(404,"Knowledge case or source not found") from exc
        except (ValueError,FileExistsError) as exc:raise HTTPException(409,str(exc)) from exc

    @router.get("/knowledge",response_model=list[KnowledgeSummary])
    def search(project_id:UUID,response:Response,q:str=Query("",max_length=200),scope:str=Query("approved",pattern="^(approved|own)$"),repo:ProjectLibrary=Depends(library)):
        response.headers["Cache-Control"]="no-store"
        return call(repo,"search",project_id,q,scope)

    @router.get("/knowledge/{case_id}",response_model=KnowledgeDetail)
    def detail(project_id:UUID,case_id:UUID,response:Response,repo:ProjectLibrary=Depends(library)):
        response.headers["Cache-Control"]="no-store"
        return call(repo,"for_project",project_id,case_id)

    @router.post("/knowledge/{case_id}/events",response_model=KnowledgeDetail,status_code=201)
    def change(project_id:UUID,case_id:UUID,request:ChangeRequest,repo:ProjectLibrary=Depends(library)):
        return call(repo,"change",project_id,case_id,request)

    @router.post("/investigations/{investigation_id}/improvements/{improvement_id}/knowledge",response_model=KnowledgeDetail,status_code=201)
    def create(project_id:UUID,investigation_id:UUID,improvement_id:UUID,request:CreateCase,repo:ProjectLibrary=Depends(library)):
        return call(repo,"create",project_id,investigation_id,improvement_id,request)

    @router.get("/investigations/{investigation_id}/knowledge",response_model=list[ReferenceEntry])
    def references(project_id:UUID,investigation_id:UUID,response:Response,repo:ProjectLibrary=Depends(library)):
        response.headers["Cache-Control"]="no-store"
        return call(repo,"references",project_id,investigation_id)

    @router.post("/investigations/{investigation_id}/knowledge",response_model=list[ReferenceEntry],status_code=201)
    def attach(project_id:UUID,investigation_id:UUID,request:ReferenceRequest,repo:ProjectLibrary=Depends(library)):
        return call(repo,"attach",project_id,investigation_id,request)
    return router
