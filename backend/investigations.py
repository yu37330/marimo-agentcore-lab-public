"""既存プロジェクトへローカル共同分析APIを追加する。"""
import os
from urllib.parse import urlsplit
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Request,Response
from backend.projects import library
from backend.visual_exploration import guard as exploration_guard
from shared.project_library import ProjectLibrary
from shared.investigation_contracts import Investigation,InvestigationCreate,InvestigationDetail,EventRequest,IterationRequest,AttachExploration
from shared.investigation_library import InvestigationLibrary,export_available

def local_config():
    if os.environ.get("ARTIFACT_BUCKET") or os.environ.get("AGENT_RUNTIME_ARN"):
        raise HTTPException(503,"Investigation is local synthetic-only")

def iteration_config(request:Request):
    if not export_available():
        raise HTTPException(503,"Enable local Linux iteration export first")
    host=request.headers.get("host","")
    parsed=urlsplit("http://"+host)
    origin=request.headers.get("origin")
    if (not request.client or request.client.host not in ("127.0.0.1","::1") or parsed.hostname not in ("127.0.0.1","localhost","::1")
        or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment
        or request.headers.get("sec-fetch-site")=="cross-site" or (origin and origin!="http://"+host)):
        raise HTTPException(403,"Loopback same-origin requests only")

def render_iteration(*args):
    from agentcore.iteration_exporter import render_iteration as render
    return render(*args)

def make_investigation_router():
    router=APIRouter(prefix="/api/projects/{project_id}/investigations",tags=["investigations"],dependencies=[Depends(local_config)])
    def call(repo,method,*args):
        if repo.store.bucket:raise HTTPException(503,"Investigation is local synthetic-only")
        try:return getattr(InvestigationLibrary(repo),method)(*args)
        except FileNotFoundError as exc:raise HTTPException(404,"Investigation or source analysis not found") from exc
        except (ValueError,FileExistsError) as exc:raise HTTPException(409,str(exc)) from exc

    @router.get("",response_model=list[Investigation])
    def list_cases(project_id:UUID,repo:ProjectLibrary=Depends(library)):
        return call(repo,"list",project_id)

    @router.post("",response_model=InvestigationDetail,status_code=201)
    def create(project_id:UUID,request:InvestigationCreate,repo:ProjectLibrary=Depends(library)):
        return call(repo,"create",project_id,request)

    @router.get("/{investigation_id}",response_model=InvestigationDetail)
    def detail(project_id:UUID,investigation_id:UUID,repo:ProjectLibrary=Depends(library)):
        return call(repo,"detail",project_id,investigation_id)

    @router.post("/{investigation_id}/events",response_model=InvestigationDetail,status_code=201)
    def append(project_id:UUID,investigation_id:UUID,request:EventRequest,http_request:Request,repo:ProjectLibrary=Depends(library)):
        if isinstance(request.action,AttachExploration):exploration_guard(http_request)
        return call(repo,"append",project_id,investigation_id,request)

    @router.post("/{investigation_id}/iterations",response_model=InvestigationDetail,status_code=201,dependencies=[Depends(iteration_config)])
    def iterate(project_id:UUID,investigation_id:UUID,request:IterationRequest,response:Response,repo:ProjectLibrary=Depends(library)):
        response.headers["Cache-Control"]="no-store"
        return call(repo,"iterate",project_id,investigation_id,request,render_iteration)
    return router
