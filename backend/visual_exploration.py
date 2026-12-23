"""保存済みの既知合成スナップショットだけを可視化する読み取り専用API。"""
import os
from hashlib import sha256
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from backend.projects import library
from examples.visual_exploration_engine import ROOT,MAX_BYTES,Table,project_table
from shared.project_library import ProjectLibrary

def enabled():
    return (os.environ.get("FACTORY_EXPLORER") == "1"
            and os.environ.get("AGENT_MODE", "demo") == "demo"
            and not os.environ.get("ARTIFACT_BUCKET")
            and not os.environ.get("AGENT_RUNTIME_ARN"))


def guard(request: Request):
    if (not enabled() or not request.client
            or request.client.host not in {"127.0.0.1", "::1"}
            or request.url.hostname not in {"localhost", "127.0.0.1", "::1"}):
        raise HTTPException(503, "Exploration requires opt-in local synthetic demo")
    # 別サイトからの読み取りを許可しない。Viteの開発proxyは同一originのGET。
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403, "Cross-site exploration is not allowed")


def snapshot(repo: ProjectLibrary, project_id: UUID, analysis_id: UUID, table: Table):
    if repo.store.bucket:
        raise HTTPException(503, "Exploration is local-only")
    try:
        repo.project(project_id)
        run = repo.run(project_id, analysis_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, "Project or saved analysis not found") from exc
    except ValueError as exc:
        raise HTTPException(409, "Saved analysis identity is invalid") from exc
    result = run.result
    if (result.analysis_id != analysis_id or result.mode != "demo"
            or not result.plan or not result.data_sha256 or result.plan.kind == "unsupported"):
        raise HTTPException(409, "Saved demo snapshot provenance is required")
    measured = result.plan.kind == "measurement_research"
    if measured != (table != "production"):
        raise HTTPException(422, "Table does not match saved dataset")
    name = "measurements.json" if measured else "sample.csv"
    try:
        data = repo.store.read_bytes(f"workspaces/{analysis_id}/{name}", max_bytes=MAX_BYTES)
        if sha256(data).hexdigest() != result.data_sha256:
            raise ValueError("Snapshot digest mismatch")
        rows, descriptors, scope = project_table(data, table)
    except FileNotFoundError as exc:
        raise HTTPException(404, "Saved input snapshot not found") from exc
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(409, "Snapshot is not an eligible intact synthetic fixture") from exc
    return {"project_id": str(project_id), "analysis_id": str(analysis_id),
            "data_sha256": result.data_sha256, "table": table, "synthetic_only": True,
            "scope": scope, "row_count": len(rows), "fields": descriptors, "data": rows}


def make_exploration_router():
    router = APIRouter(tags=["visual-exploration"])

    @router.get("/api/visual-exploration")
    def capability(request: Request, response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            guard(request)
        except HTTPException:
            return {"enabled": False}
        return {"enabled": True}

    @router.get("/api/projects/{project_id}/runs/{analysis_id}/exploration/{table}",
                dependencies=[Depends(guard)])
    def explore(project_id: UUID, analysis_id: UUID, table: Table,
                response: Response, repo: ProjectLibrary = Depends(library)):
        response.headers["Cache-Control"] = "no-store"
        return snapshot(repo, project_id, analysis_id, table)

    return router
