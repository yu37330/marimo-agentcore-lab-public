"""将来のスケジューラからも呼べる一回実行CLI。実際の定期設定は作らない。"""
import argparse
from datetime import date
from pathlib import Path
from agentcore.monitoring import check_once
from examples.detector_catalog import CATALOG, DEFAULT_DETECTOR
from shared.monitoring_contracts import MonitorRequest
from shared.storage import Store

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--as-of",type=date.fromisoformat,required=True)
    p.add_argument("--detector",choices=list(CATALOG),default=DEFAULT_DETECTOR)
    p.add_argument("--dimension",choices=["equipment","product","lane"],default="equipment")
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--render-on-alert",action="store_true")
    a=p.parse_args()
    record=check_once(MonitorRequest(as_of=a.as_of,detector_id=a.detector,dimension=a.dimension,
        render_on_alert=a.render_on_alert),Store(root=a.output))
    print(record.model_dump_json(),flush=True)
    return 1 if record.status in ("failed","running") else 0

if __name__=="__main__":
    raise SystemExit(main())
