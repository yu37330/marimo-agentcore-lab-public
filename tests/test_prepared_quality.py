import json
from pathlib import Path
import pytest
from agentcore.quality import verify_exports
from examples.mock_simulator import load_rows, simulate, levels_for
from shared.contracts import AnalysisPlan

DATA=(Path(__file__).resolve().parents[1]/"examples"/"sample.csv").read_bytes()
ROWS=load_rows(DATA)
PLAN=AnalysisPlan(kind="simulation",mock_recovery_pct=50)

def put_manifest(work,view,reports,default):
    path=work/"dist"/view/"_marimo-studio"/"views"/view/"zero-python"/"digest"/"index.json"
    path.parent.mkdir(parents=True,exist_ok=True)
    doc={"schema":"marimo-export.export.v1","default_state":str(default),"states":{
        str(p):{"outputs":{"value:report":{"value":r}}} for p,r in reports.items()
    }}
    path.write_text(json.dumps(doc),encoding="utf-8")

def test_prepared_quality_gate(tmp_path):
    reports={p:simulate(ROWS,"equipment",p) for p in levels_for(50)}
    put_manifest(tmp_path,"report",{50:reports[50]},50)
    put_manifest(tmp_path,"dashboard",reports,50)
    verify_exports(tmp_path,PLAN,ROWS,reports[50])
    reports[25]["projected"]+=1
    put_manifest(tmp_path,"dashboard",reports,50)
    with pytest.raises(ValueError,match="value mismatch"):
        verify_exports(tmp_path,PLAN,ROWS,reports[50])

def test_prepared_default_mismatch(tmp_path):
    reports={p:simulate(ROWS,"equipment",p) for p in levels_for(50)}
    put_manifest(tmp_path,"report",{50:reports[50]},50)
    put_manifest(tmp_path,"dashboard",reports,25)
    with pytest.raises(ValueError,match="default"):
        verify_exports(tmp_path,PLAN,ROWS,reports[50])
