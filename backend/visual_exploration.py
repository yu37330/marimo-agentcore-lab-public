"""保存済みの既知合成スナップショットだけを可視化する読み取り専用API。"""
import os
from hashlib import sha256
from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from backend.projects import library
from examples.history_fixture import make_history
from examples.mock_simulator import load_history_rows
from examples.measurement_contracts import MeasurementBundle
from examples.measurement_fixture import fixture_bytes
from shared.project_library import ProjectLibrary

ROOT = Path(__file__).resolve().parents[1]
MAX_BYTES = 512_000
MAX_ROWS = 2000
Table = Literal["production", "quality", "cycles", "sensors"]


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


def fields(*definitions):
    return [{"fid": key, "name": label, "semanticType": semantic,
             "analyticType": "measure" if semantic == "quantitative" else "dimension"}
            for key, label, semantic in definitions]


EQUIPMENT = ("equipment", "設備", "nominal")
DAY = ("day", "測定日", "temporal")
SAMPLE_ID = ("sample_id", "サンプルID（日・設備内）", "nominal")
PRODUCTION_FIELDS = fields(EQUIPMENT, ("product", "品番", "nominal"), ("lane", "レーン", "nominal"),
                          ("plan", "計画数量（個）", "quantitative"), ("actual", "実績数量（個）", "quantitative"),
                          ("net_gap", "計画−実績（個）", "quantitative"),
                          ("positive_gap", "正の未達（個）", "quantitative"))
MEASUREMENT_FIELDS = {
    "quality": fields(DAY, EQUIPMENT, ("inspected", "検査数（個）", "quantitative"),
                      ("defective", "不良数（個）", "quantitative")),
    "cycles": fields(DAY, EQUIPMENT, SAMPLE_ID, ("duration_s", "サイクル時間（秒）", "quantitative")),
    "sensors": fields(DAY, EQUIPMENT, SAMPLE_ID, ("temperature_c", "温度（℃）", "quantitative"),
                      ("vibration_mm_s", "振動（mm/s）", "quantitative"),
                      ("current_a", "電流（A）", "quantitative")),
}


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
        # データ契約だけでは実データでない証明にならない。既知fixtureとの完全照合も必須。
        if measured:
            if data != fixture_bytes():
                raise ValueError("Unknown measurement fixture")
            bundle = MeasurementBundle.model_validate_json(data)
            rows = [r.model_dump(mode="json") for r in getattr(bundle, table)]
            descriptors = MEASUREMENT_FIELDS[table]
            scope = "設備・日別集計" if table == "quality" else "日・設備・サンプル単位"
        else:
            sample = (ROOT / "examples" / "sample.csv").read_bytes()
            known = {sample.replace(b"\r\n", b"\n"), make_history(sample)}
            if data.replace(b"\r\n", b"\n") not in known:
                raise ValueError("Unknown production fixture")
            rows = load_history_rows(data)
            for row in rows:
                row["net_gap"] = row["plan"] - row["actual"]
                row["positive_gap"] = max(0, row["net_gap"])
            dated = "date" in rows[0]
            descriptors = (fields(("date", "生産日", "temporal")) if dated else []) + PRODUCTION_FIELDS
            scope = "保存済み全日・全行（既存ダッシュボードの最新日集計とは異なる）" if dated else "日付なし・保存済み全行"
        if not rows or len(rows) > MAX_ROWS:
            raise ValueError("Row budget exceeded or empty snapshot")
        # 既知列の投影だけ。Notebook、任意パス、未許可列は公開しない。
        rows = [{f["fid"]: row[f["fid"]] for f in descriptors} for row in rows]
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
