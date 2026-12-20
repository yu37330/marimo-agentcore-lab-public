"""ローカルの合成データ監視API。AWS環境では無効。"""
import os
from fastapi import APIRouter, Depends, HTTPException
from agentcore.monitoring import catalog_info, check_once, history
from shared.monitoring_contracts import MonitorRequest, MonitorRecord
from shared.storage import Store

def monitor_store():
    if os.environ.get("ARTIFACT_BUCKET") or os.environ.get("AGENT_RUNTIME_ARN"):
        raise HTTPException(503,"Synthetic monitoring is local-only")
    return Store()

def make_monitor_router(public_result):
    router=APIRouter(prefix="/api/monitoring",tags=["monitoring"])

    def present(record):
        if record.result:
            return record.model_copy(update={"result":public_result(record.result)})
        return record

    @router.get("/catalog")
    def get_catalog(store: Store=Depends(monitor_store)):
        return catalog_info()

    @router.get("/checks",response_model=list[MonitorRecord])
    def get_checks(store: Store=Depends(monitor_store)):
        return [present(record) for record in history(store)]

    @router.post("/checks",response_model=MonitorRecord)
    def run_check(request: MonitorRequest,store: Store=Depends(monitor_store)):
        try:
            return present(check_once(request,store))
        except ValueError as exc:
            raise HTTPException(422,"Invalid synthetic monitoring request") from exc

    return router
