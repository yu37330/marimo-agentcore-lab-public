"""既存Fargateへ移植するBFF。PoCはローカル専用の認証なし。"""
import logging
from contextlib import asynccontextmanager
import os
from pathlib import Path
from uuid import UUID, uuid4
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from shared.contracts import AnalysisRequest, RunRequest, AnalysisResult
from shared.storage import Store, safe_key, PUBLIC_VIEWS
from backend.projects import make_router
from backend.workspace import make_workspace_router
from backend.visual_exploration import make_exploration_router
from backend.analysis_progress import make_progress_router, manager as progress_manager
from backend.monitoring import make_monitor_router
from backend.templates import make_template_router
from backend.investigations import make_investigation_router
from backend.improvements import make_improvement_router
from backend.knowledge import make_knowledge_router
from backend.live_routes import make_live_router, manager as live_manager

logger = logging.getLogger(__name__)
@asynccontextmanager
async def lifespan(app):
    try:
        yield
    finally:
        await progress_manager.shutdown()
        await run_in_threadpool(live_manager.shutdown)

app = FastAPI(title="Fargate analysis BFF", lifespan=lifespan)
origin = os.environ.get("ARTIFACT_ORIGIN", "http://127.0.0.1:8000").rstrip("/")
frames = os.environ.get("APP_FRAME_ANCESTORS", "'self' http://127.0.0.1:5173 http://localhost:5173")
# 本番では必ず既存の認証済みproxy/認可middlewareで両ホストを保護。
# この設定は認証を実装するものではない。

def invoke_aws(payload: RunRequest, arn: str):
    import boto3
    from botocore.config import Config
    client = boto3.client("bedrock-agentcore", config=Config(read_timeout=900, retries={"total_max_attempts": 1}))
    session_id = str(uuid4())
    response = None
    try:
        response = client.invoke_agent_runtime(
            agentRuntimeArn=arn, runtimeSessionId=session_id,
            contentType="application/json", accept="application/json",
            payload=payload.model_dump_json().encode(),
        )
        body = response["response"]
        try:
            result = AnalysisResult.model_validate_json(body.read())
        finally:
            body.close()
        return result
    finally:
        # 完了・失敗の双方で停止を試みる。失敗時はidle timeoutが安全網。
        try:
            client.stop_runtime_session(agentRuntimeArn=arn, runtimeSessionId=session_id)
        except Exception:
            logger.exception("AgentCore session stop failed: %s", session_id)

@app.get("/health")
def health():
    return {"status": "ok"}

def public_result(result: AnalysisResult) -> AnalysisResult:
    return result.model_copy(update={"artifacts":{
        view:f"{origin}/artifacts/{result.analysis_id}/{view}/index.html"
        for view in sorted(PUBLIC_VIEWS) if view in result.artifacts
    }})

async def _execute_run(run: RunRequest) -> AnalysisResult:
    try:
        arn = os.environ.get("AGENT_RUNTIME_ARN")
        if arn:
            if not os.environ.get("ARTIFACT_ORIGIN") or not os.environ.get("APP_FRAME_ANCESTORS"):
                raise RuntimeError("Configure dedicated artifact origin and frame ancestors before AWS use")
            result = await run_in_threadpool(invoke_aws, run, arn)
        else:
            async with httpx.AsyncClient(timeout=900) as client:
                url = os.environ.get("LOCAL_AGENT_URL", "http://127.0.0.1:8080")
                response = await client.post(url + "/invocations", json=run.model_dump(mode="json"))
                if response.status_code == 422:
                    raise HTTPException(422,"Unsupported or invalid analysis request")
                response.raise_for_status()
                result = AnalysisResult.model_validate(response.json())
        if result.analysis_id != run.analysis_id:
            raise ValueError("Unexpected analysis id")
        if set(result.artifacts) != PUBLIC_VIEWS:
            raise ValueError("Runtime returned incomplete artifact views")
        # Persist canonical relative paths, never model-supplied or deployment-specific URLs.
        return result.model_copy(update={"artifacts":{
            view:f"/artifacts/{run.analysis_id}/{view}/index.html"
            for view in sorted(PUBLIC_VIEWS)
        }})
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Analysis failed")
        raise HTTPException(502, "Analysis failed. Check server logs.") from exc

@app.post("/api/analyze", response_model=AnalysisResult)
async def analyze(request: AnalysisRequest):
    run = RunRequest(analysis_id=uuid4(), prompt=request.prompt)
    return public_result(await _execute_run(run))

# Resolve the function on each call so integration tests can inject a local runtime.
app.include_router(make_router(lambda payload: _execute_run(payload), public_result))
app.include_router(make_progress_router(lambda payload: _execute_run(payload)))
app.include_router(make_exploration_router())
app.include_router(make_monitor_router(public_result))
app.include_router(make_workspace_router(public_result))
app.include_router(make_template_router(lambda payload:_execute_run(payload),public_result))
app.include_router(make_live_router(public_result))
app.include_router(make_investigation_router())
app.include_router(make_improvement_router())
app.include_router(make_knowledge_router())

@app.get("/artifacts/{analysis_id}/{view}/{path:path}")
def artifact(analysis_id: UUID, view: str, path: str):
    try:
        key = safe_key(analysis_id, view, path)
        body, content_type = Store().get(key)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(404, "Not found") from exc
    def chunks():
        try:
            while chunk := body.read(256 * 1024):
                yield chunk
        finally:
            body.close()
    return StreamingResponse(chunks(), media_type=content_type, headers={
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": f"frame-ancestors {frames}",
    })

# Vite buildをFargateで配信。APIより後に登録する。
dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
