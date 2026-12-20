"""専用loopback BFFだけに許可するlive開発API。"""
import os
import sys
from urllib.parse import urlsplit
from uuid import UUID
import logging
from fastapi import APIRouter,Depends,HTTPException,Request,Response
from backend.live_workbench import LiveManager,LiveStart,LiveApply,LiveView,LiveConflict
from shared.project_library import ProjectLibrary
from shared.storage import Store
from shared.contracts import RunRecord

manager=LiveManager()
log=logging.getLogger(__name__)

def live_repo(request: Request):
    # 通常のBFFやクラウド環境では実行できない。単一ローカルworker専用。
    if os.environ.get("FACTORY_LIVE_WORKBENCH")!="1" or not sys.platform.startswith("linux") or os.environ.get("ARTIFACT_BUCKET") or os.environ.get("AGENT_RUNTIME_ARN"):
        raise HTTPException(503,"Local live workbench is disabled")
    host=request.headers.get("host","")
    parsed=urlsplit("http://"+host)
    origin=request.headers.get("origin")
    if (not request.client or request.client.host not in ("127.0.0.1","::1") or parsed.hostname not in ("127.0.0.1","localhost","::1")
        or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment
        or request.headers.get("sec-fetch-site")=="cross-site" or (origin and origin!="http://"+host)):
        raise HTTPException(403,"Loopback same-origin requests only")
    return ProjectLibrary(Store())

def no_cache(response: Response):
    response.headers["Cache-Control"]="no-store"
    response.headers["Referrer-Policy"]="no-referrer"

def make_live_router(public_result,controller=manager):
    router=APIRouter(prefix="/api/projects/{project_id}/live",tags=["live"])
    def call(fn,*args):
        try:return fn(*args)
        except FileNotFoundError as exc:raise HTTPException(404,"Live session or parent not found") from exc
        except (LiveConflict,ValueError,FileExistsError) as exc:raise HTTPException(409,str(exc)) from exc
        except Exception as exc:
            # トークン付きURLやCLIの出力はHTTP応答に出さない。
            log.error("Local live operation failed (%s)",type(exc).__name__)
            raise HTTPException(502,"Live operation failed; inspect local workspace") from exc

    @router.get("",response_model=LiveView|None)
    def get(project_id: UUID,response: Response,repo: ProjectLibrary=Depends(live_repo)):
        no_cache(response);return call(controller.get,repo,project_id)

    @router.post("",response_model=LiveView)
    def start(project_id: UUID,body: LiveStart,response: Response,repo: ProjectLibrary=Depends(live_repo)):
        no_cache(response);return call(controller.start,repo,project_id,body.parent_analysis_id)

    @router.post("/{session_id}/apply",response_model=LiveView)
    def apply(project_id: UUID,session_id: UUID,body: LiveApply,response: Response,repo: ProjectLibrary=Depends(live_repo)):
        no_cache(response);return call(controller.apply,repo,project_id,session_id,body.chat_note)

    @router.post("/{session_id}/save",response_model=RunRecord)
    def save(project_id: UUID,session_id: UUID,response: Response,repo: ProjectLibrary=Depends(live_repo)):
        no_cache(response)
        record=call(controller.save,repo,project_id,session_id)
        return record.model_copy(update={"result":public_result(record.result)})

    @router.post("/{session_id}/close",response_model=LiveView)
    def close(project_id: UUID,session_id: UUID,response: Response,repo: ProjectLibrary=Depends(live_repo)):
        no_cache(response);return call(controller.close,repo,project_id,session_id)
    return router
