"""合成データ限定の1回実行。監視と調査のゲート、重複防止、履歴を管理する。"""
import csv
import io
import json
import logging
import os
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from uuid import UUID, NAMESPACE_URL, uuid5

from examples.detector_catalog import catalog, scan_detector, investigate
from examples.history_fixture import make_history
from examples.mock_simulator import load_history_rows
from shared.contracts import AnalysisPlan, RunRequest
from shared.monitoring_contracts import MonitorRecord, MonitorRequest
from shared.storage import Store, PUBLIC_VIEWS

PROJECT=Path(__file__).resolve().parents[1]
PIPELINE_VERSION="synthetic-monitor-v1"
log=logging.getLogger(__name__)

def demo_source() -> bytes:
    return make_history((PROJECT/"examples"/"sample.csv").read_bytes())

def catalog_info() -> dict:
    return {"detectors":catalog(),"dates":sorted({r["date"] for r in load_history_rows(demo_source())}),
            "source":"固定の合成生産履歴","synthetic_only":True}

def snapshot_at(data: bytes, day: str) -> bytes:
    rows=load_history_rows(data)
    if "date" not in rows[0] or not any(r["date"]==day for r in rows):
        raise ValueError("No dated observations for the requested date")
    stream=io.StringIO(newline="")
    writer=csv.DictWriter(stream,fieldnames=["date","equipment","product","lane","plan","actual"],lineterminator="\n")
    writer.writeheader()
    writer.writerows(r for r in rows if r["date"]<=day)
    return stream.getvalue().encode("utf-8")

def local_only(store: Store):
    if store.bucket or os.environ.get("AGENT_RUNTIME_ARN") or os.environ.get("ARTIFACT_BUCKET"):
        raise ValueError("Monitoring prototype is local synthetic-only")

def load_record(store: Store, check_id: UUID) -> MonitorRecord:
    for prefix in ("checks","claims"):
        try:
            return MonitorRecord.model_validate_json(store.read_bytes(f"monitoring/{prefix}/{check_id}.json",max_bytes=2_000_000))
        except FileNotFoundError:
            continue
    raise FileNotFoundError(str(check_id))

def history(store: Store) -> list[MonitorRecord]:
    local_only(store)
    return sorted([load_record(store,UUID(Path(k).stem)) for k in store.list_keys("monitoring/claims/")],
                  key=lambda r:(r.created_at,str(r.check_id)),reverse=True)

def render_alert(data, request, check_id, store):
    # 固定プランを使用し、自然言語プランナーやBedrockを呼ばない。
    from agentcore.exporter import build_and_publish
    selected=AnalysisPlan(kind="anomaly",dimension=request.dimension,anomaly_detector=request.detector_id)
    run=RunRequest(analysis_id=check_id,prompt="固定監視ポリシーによる異常候補の調査")
    return build_and_publish(run,selected,data,store,mode="demo")

def check_once(request: MonitorRequest, store: Store, *, renderer=None, investigator=None) -> MonitorRecord:
    local_only(store)
    data=snapshot_at(demo_source(),request.as_of.isoformat())
    digest=sha256(data).hexdigest()
    # データ、検知条件、出力方針、パイプライン版が同一なら一度だけ実行する。
    identity=json.dumps({"version":PIPELINE_VERSION,"data":digest,"request":request.model_dump(mode="json")},
                         sort_keys=True,separators=(",",":"))
    check_id=uuid5(NAMESPACE_URL,identity)
    claim=MonitorRecord(check_id=check_id,request=request,data_sha256=digest,created_at=datetime.now(timezone.utc))
    try:
        store.put_record(f"monitoring/claims/{check_id}.json",claim.model_dump_json().encode())
    except FileExistsError:
        # 完了済み・実行中・失敗済みを再利用。並行起動で二重調査しない。
        return load_record(store,check_id)
    report=None
    investigated=False
    result=None
    error=None
    status="failed"
    try:
        report=scan_detector(data,request.dimension,request.detector_id)
        if report["candidate_count"]>0:
            report=(investigator or investigate)(data,report)
            investigated=True
            status="alert"
            if request.render_on_alert:
                result=(renderer or render_alert)(data,request,check_id,store)
                expected=AnalysisPlan(kind="anomaly",dimension=request.dimension,anomaly_detector=request.detector_id)
                if result.analysis_id!=check_id or result.data_sha256!=digest or result.plan!=expected or result.mode!="demo" or set(result.artifacts)!=PUBLIC_VIEWS:
                    result=None
                    raise ValueError("Alert artifact provenance mismatch")
        elif report["not_evaluable_count"]:
            status="data_insufficient"
        else:
            status="no_candidate"
    except Exception:
        log.exception("Synthetic monitor failed: %s",check_id)
        status="failed"
        result=None
        error="監視処理に失敗しました。詳細はローカル実行ログを確認してください。"
    final=claim.model_copy(update={"finished_at":datetime.now(timezone.utc),"status":status,
        "report":report,"investigated":investigated,"result":result,"error":error})
    store.put_record(f"monitoring/checks/{check_id}.json",final.model_dump_json().encode())
    return final
