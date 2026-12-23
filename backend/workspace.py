"""統合ワークスペースの保存と、信頼済み合成データを用いた再実行・監視引継ぎ。"""
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4, uuid5
import os
import sys

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import Field, model_validator
from typing import Literal

from backend.projects import library
from shared.contracts import AnalysisPlan, AnalysisResult, Digest, Title, RunOrigin, RunRequest, ProjectRunRequest
from shared.investigation_contracts import StrictModel, ExplorationSpec, canonical_sha256
from shared.investigation_library import InvestigationLibrary
from shared.project_library import ProjectLibrary, now
from shared.storage import PUBLIC_VIEWS
from examples.investigation_engine import snapshot_context
from examples.visual_exploration_engine import calculate, Table
from examples.history_fixture import extended_history
from examples.mock_simulator import load_history_rows, load_rows, describe
from agentcore.monitoring import demo_source, snapshot_at, load_record

ROOT=Path(__file__).resolve().parents[1]


def enabled():
    return (not os.environ.get("ARTIFACT_BUCKET") and not os.environ.get("AGENT_RUNTIME_ARN")
            and os.environ.get("AGENT_MODE","demo")=="demo")


def guard(request: Request):
    if (not enabled() or not request.client or request.client.host not in {"127.0.0.1","::1"}
            or request.url.hostname not in {"localhost","127.0.0.1","::1"}):
        raise HTTPException(503,"Workspace library is local synthetic-only")
    origin=request.headers.get("origin")
    allowed={str(request.base_url).rstrip("/"),"http://localhost:5173","http://127.0.0.1:5173"}
    if request.headers.get("sec-fetch-site")=="cross-site" or origin and origin not in allowed:
        raise HTTPException(403,"Loopback same-origin requests only")


def require_local(repo):
    if repo.store.bucket or not enabled():
        raise ValueError("Workspace is local synthetic-only")


class ExplorationView(StrictModel):
    table: Table
    spec: ExplorationSpec


class SaveWorkspace(StrictModel):
    title: Title
    analysis_id: UUID
    view: Literal["dashboard","report","slides","exploration"]="dashboard"
    exploration: ExplorationView|None=None
    investigation_id: UUID|None=None

    @model_validator(mode="after")
    def check_view(self):
        if (self.view=="exploration")!=(self.exploration is not None):
            raise ValueError("Exploration view requires explicit saved conditions")
        return self


class ReplayRequest(StrictModel):
    target_data_sha256: Digest
    recipe_sha256: Digest


class MonitorImport(StrictModel):
    check_id: UUID


def read_source(repo,pid,aid):
    require_local(repo)
    ctx,data=snapshot_context(repo,pid,aid)
    run=repo.run(pid,aid)
    return run,ctx,data


def save_workspace(repo,pid,request):
    run,ctx,data=read_source(repo,pid,request.analysis_id)
    if request.exploration:
        if (ctx.kind=="production")!=(request.exploration.table=="production"):
            raise ValueError("Exploration data kind mismatch")
        calculate(data,request.exploration.table,request.exploration.spec)
    elif request.view not in run.result.artifacts:
        raise ValueError("Saved view unavailable")
    inv=None
    if request.investigation_id:
        inv=InvestigationLibrary(repo).detail(pid,request.investigation_id)
        if inv.investigation.dataset.data_sha256!=ctx.data_sha256:
            raise ValueError("Investigation snapshot mismatch")
    value={"workspace_id":str(uuid4()),"project_id":str(pid),"created_at":now().isoformat(),
           **request.model_dump(mode="json"),"data_sha256":ctx.data_sha256,
           "run_sha256":canonical_sha256(run.model_dump(mode="json")),
           "investigation_revision":inv.revision if inv else None,
           "investigation_sha256":canonical_sha256([e.model_dump(mode="json") for e in inv.events]) if inv else None}
    repo.store.put_record(f"projects/{pid}/workspace-saves/{value['workspace_id']}.json",json_bytes(value))
    return value


def json_bytes(value):
    import json
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()


def read_json(store,key):
    import json
    return json.loads(store.read_bytes(key,max_bytes=256_000))


def list_workspaces(repo,pid):
    require_local(repo);repo.project(pid)
    items=[]
    for key in repo.store.list_keys(f"projects/{pid}/workspace-saves/"):
        value=read_json(repo.store,key)
        if value["project_id"]!=str(pid) or Path(key).stem!=value["workspace_id"]:
            raise ValueError("Workspace identity mismatch")
        items.append(value)
    return sorted(items,key=lambda v:(v["created_at"],v["workspace_id"]),reverse=True)


def restore_workspace(repo,pid,wid):
    require_local(repo)
    value=read_json(repo.store,f"projects/{pid}/workspace-saves/{wid}.json")
    if value["project_id"]!=str(pid) or value["workspace_id"]!=str(wid):
        raise ValueError("Workspace identity mismatch")
    run,ctx,data=read_source(repo,pid,UUID(value["analysis_id"]))
    if ctx.data_sha256!=value["data_sha256"] or canonical_sha256(run.model_dump(mode="json"))!=value["run_sha256"]:
        raise ValueError("Saved analysis changed")
    saved_request=SaveWorkspace.model_validate({k:value[k] for k in ("title","analysis_id","view","exploration","investigation_id")})
    if saved_request.exploration:
        calculate(data,saved_request.exploration.table,saved_request.exploration.spec)
    inv=None
    if value["investigation_id"]:
        current=InvestigationLibrary(repo).detail(pid,UUID(value["investigation_id"]))
        revision=value["investigation_revision"]
        if current.revision<revision or current.investigation.dataset.data_sha256!=ctx.data_sha256:
            raise ValueError("Saved investigation changed")
        events=current.events[:revision]
        if canonical_sha256([e.model_dump(mode="json") for e in events])!=value["investigation_sha256"]:
            raise ValueError("Saved investigation history changed")
        inv=current.model_copy(update={"revision":revision,"events":events,"iteration_export_available":False})
    return {"checkpoint":value,"investigation":inv}


def replay_recipe():
    # 実行時の現行レシピを固定。旧コードの任意実行はしない。
    names=("backend/workspace.py","shared/contracts.py","agentcore/exporter.py","agentcore/quality.py","agentcore/input_signature.py",
           "examples/analysis.py","examples/simulation.py","examples/anomaly_notebook.py",
           "examples/research_notebook.py","examples/exploration_notebook.py","examples/mock_simulator.py",
           "examples/history_fixture.py","examples/anomaly_engine.py","examples/detector_catalog.py",
           "examples/cusum_detector.py","examples/research_engine.py","examples/exploration_engine.py",
           "pyproject.toml","uv.lock")
    h=sha256(b"factory-replay-v1")
    for name in names:
        h.update(name.encode()+b"\0"+(ROOT/name).read_text(encoding="utf-8").encode()+b"\0")
    return h.hexdigest()


def latest_source():
    return extended_history((ROOT/"examples/sample.csv").read_bytes(),(ROOT/"examples/improvement_followup.csv").read_bytes())


def comparable(data,plan):
    metrics=describe(load_rows(data),plan.dimension)
    return {k:metrics[k] for k in ("planned","actual","attainment_pct","breakdown")}


def replay_preview(repo,pid,aid):
    run,ctx,data=read_source(repo,pid,aid)
    plan=run.result.plan
    if ctx.kind!="production" or plan.kind not in {"analysis","simulation","anomaly","research","exploration"}:
        return {"available":False,"reason":"現在の最新データ再実行は固定生産プランのみ対応します。"}
    target=latest_source()
    target_day=max(r["date"] for r in load_history_rows(target))
    digest=sha256(target).hexdigest()
    if target_day<=ctx.as_of or digest==ctx.data_sha256:
        return {"available":False,"reason":"利用可能な合成データに、元の分析より新しい日付はありません。"}
    before=comparable(data,plan);after=comparable(target,plan)
    return {"available":True,"source_analysis_id":str(aid),"source_as_of":ctx.as_of,
            "target_as_of":target_day,"source_data_sha256":ctx.data_sha256,"target_data_sha256":digest,
            "recipe_sha256":replay_recipe(),"plan":plan.model_dump(mode="json"),
            "before":before,"after":after,"change_pp":round(after["attainment_pct"]-before["attainment_pct"],2),
            "render_available":render_available(),
            "limitation":"固定合成データ・保存済み単一プランを現行の信頼済みレシピで実行。過去Notebookコードや系譜全体の完全再生ではありません。差分は記述比較です。"}


def render_available():
    return sys.platform.startswith("linux")


def render(request,plan,data,store):
    if not render_available():
        raise ValueError("Studio生成はLinux/WSL環境が必要です")
    from agentcore.exporter import build_and_publish
    return build_and_publish(request,plan,data,store,mode="demo")


def publish_root(repo,pid,aid,plan,data,origin,prompt):
    # 同じ条件で作成済みのRunがあれば読み出す。中断時に自動で再実行しない。
    try:
        run=repo.run(pid,aid)
    except FileNotFoundError:
        run=None
    if run:
        if run.origin!=origin or run.result.plan!=plan or run.result.data_sha256!=sha256(data).hexdigest():
            raise ValueError("Existing run provenance mismatch")
        return run
    if not render_available():
        raise ValueError("Studio生成はLinux/WSL環境が必要です")
    try:
        repo.store.put_record(f"projects/{pid}/workspace-claims/{aid}.json",json_bytes(origin.model_dump(mode="json")))
    except FileExistsError as exc:
        raise ValueError("同じ実行の受付記録があります。履歴を確認してください。中断時も自動再実行しません。") from exc
    if any((repo.store.root/f"{prefix}/{aid}").exists() for prefix in ("artifacts","workspaces")):
        raise ValueError("Existing unregistered artifacts require review")
    result=render(RunRequest(analysis_id=aid,prompt=prompt),plan,data,repo.store)
    if (result.analysis_id!=aid or result.plan!=plan or result.mode!="demo"
            or result.data_sha256!=sha256(data).hexdigest() or set(result.artifacts)!=PUBLIC_VIEWS
            or replay_recipe()!=origin.recipe_sha256):
        raise ValueError("Rendered analysis provenance mismatch")
    return repo.record_run(pid,ProjectRunRequest(prompt=prompt),result,origin=origin)


def replay(repo,pid,aid,request):
    preview=replay_preview(repo,pid,aid)
    if not preview["available"]:
        raise ValueError(preview["reason"])
    if request.target_data_sha256!=preview["target_data_sha256"] or request.recipe_sha256!=preview["recipe_sha256"]:
        raise ValueError("Replay preview changed; confirm again")
    source=repo.run(pid,aid)
    data=latest_source()
    if sha256(data).hexdigest()!=request.target_data_sha256:
        raise ValueError("Target snapshot changed")
    origin=RunOrigin(kind="replay",source_id=aid,source_data_sha256=source.result.data_sha256,
                     target_as_of=preview["target_as_of"],recipe_sha256=request.recipe_sha256)
    target=uuid5(pid,"replay:"+str(aid)+":"+request.target_data_sha256+":"+request.recipe_sha256)
    return publish_root(repo,pid,target,source.result.plan,data,origin,
                        ("保存プランの再実行："+source.prompt)[:2000])


def import_monitor(repo,pid,check_id):
    require_local(repo);repo.project(pid)
    record=load_record(repo.store,check_id)
    if record.check_id!=check_id or record.status!="alert" or not record.report or not record.investigated:
        raise ValueError("Only completed alert investigations can be imported")
    day=record.request.as_of.isoformat()
    data=snapshot_at(demo_source(),day)
    if sha256(data).hexdigest()!=record.data_sha256:
        raise ValueError("Monitoring snapshot changed")
    from examples.detector_catalog import scan_detector, investigate
    if investigate(data,scan_detector(data,record.request.dimension,record.request.detector_id))!=record.report:
        raise ValueError("Stored monitor evidence differs from current fixed rule")
    plan=AnalysisPlan(kind="anomaly",dimension=record.request.dimension,anomaly_detector=record.request.detector_id)
    origin=RunOrigin(kind="monitor",source_id=check_id,source_data_sha256=record.data_sha256,
                     target_as_of=day,recipe_sha256=replay_recipe())
    aid=uuid5(pid,"monitor:"+str(check_id)+":"+origin.recipe_sha256)
    return publish_root(repo,pid,aid,plan,data,origin,"監視候補から分析："+day)


def run_details(repo,pid,aid):
    run,ctx,data=read_source(repo,pid,aid)
    code=None
    digest=None
    try:
        raw=repo.store.read_bytes(f"workspaces/{aid}/analysis.py",max_bytes=128_000)
        code=raw.decode("utf-8")
        digest=sha256(raw).hexdigest()
    except FileNotFoundError:
        pass
    comparison=None
    if run.origin and run.origin.kind=="replay":
        old,old_ctx,old_data=read_source(repo,pid,run.origin.source_id)
        if old.result.plan!=run.result.plan or old_ctx.data_sha256!=run.origin.source_data_sha256 or ctx.as_of!=run.origin.target_as_of:
            raise ValueError("Replay lineage changed")
        before=comparable(old_data,old.result.plan);after=comparable(data,run.result.plan)
        comparison={"source_as_of":old_ctx.as_of,"target_as_of":ctx.as_of,
                    "before":before,"after":after,"change_pp":round(after["attainment_pct"]-before["attainment_pct"],2)}
    return {"analysis_id":str(aid),"as_of":ctx.as_of,"data_sha256":ctx.data_sha256,"plan":run.result.plan,
            "notebook_source":code,"notebook_sha256":digest,"origin":run.origin,"comparison":comparison}


def make_workspace_router(public_result):
    router=APIRouter(tags=["workspace-library"])

    def call(fn,*args):
        try:return fn(*args)
        except FileNotFoundError as exc:raise HTTPException(404,"Workspace or source not found") from exc
        except (ValueError,FileExistsError) as exc:raise HTTPException(409,str(exc)) from exc

    def presented(run):
        return run.model_copy(update={"result":public_result(run.result)})

    @router.get("/api/workspace-capability")
    def capability(request:Request,response:Response):
        response.headers["Cache-Control"]="no-store"
        try:guard(request)
        except HTTPException:return {"enabled":False,"render_available":False}
        return {"enabled":True,"render_available":render_available()}

    @router.get("/api/projects/{pid}/workspace-saves",dependencies=[Depends(guard)])
    def list_saved(pid:UUID,repo:ProjectLibrary=Depends(library)):
        return call(list_workspaces,repo,pid)

    @router.post("/api/projects/{pid}/workspace-saves",status_code=201,dependencies=[Depends(guard)])
    def save(pid:UUID,body:SaveWorkspace,repo:ProjectLibrary=Depends(library)):
        return call(save_workspace,repo,pid,body)

    @router.get("/api/projects/{pid}/workspace-saves/{wid}",dependencies=[Depends(guard)])
    def restore(pid:UUID,wid:UUID,repo:ProjectLibrary=Depends(library)):
        return call(restore_workspace,repo,pid,wid)

    @router.get("/api/projects/{pid}/runs/{aid}/analysis-details",dependencies=[Depends(guard)])
    def details(pid:UUID,aid:UUID,response:Response,repo:ProjectLibrary=Depends(library)):
        response.headers["Cache-Control"]="no-store"
        return call(run_details,repo,pid,aid)

    @router.get("/api/projects/{pid}/runs/{aid}/replay-preview",dependencies=[Depends(guard)])
    def preview(pid:UUID,aid:UUID,repo:ProjectLibrary=Depends(library)):
        return call(replay_preview,repo,pid,aid)

    @router.post("/api/projects/{pid}/runs/{aid}/replay",status_code=201,dependencies=[Depends(guard)])
    def repeat(pid:UUID,aid:UUID,body:ReplayRequest,repo:ProjectLibrary=Depends(library)):
        return presented(call(replay,repo,pid,aid,body))

    @router.post("/api/projects/{pid}/monitor-import",status_code=201,dependencies=[Depends(guard)])
    def monitor(pid:UUID,body:MonitorImport,repo:ProjectLibrary=Depends(library)):
        return presented(call(import_monitor,repo,pid,body.check_id))

    return router
