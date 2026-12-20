"""プロジェクトAPIと実物のStudio成果物をローカルで確認する。"""
import argparse
from pathlib import Path
from hashlib import sha256
import json
from fastapi.testclient import TestClient
import backend.main as bff
from backend.projects import library
from agentcore.exporter import run_analysis,load_inputs
from shared.contracts import RunRequest
from shared.project_library import ProjectLibrary
from shared.storage import Store
from examples.measurement_fixture import fixture_bytes
from examples.measurement_engine import research_measurements

def main(output: Path):
    output=output.resolve()
    if output.exists():raise FileExistsError(output)
    store=Store(root=output)
    if store.bucket:raise ValueError("Local synthetic only")
    repo=ProjectLibrary(store)
    async def local(payload):
        return await run_analysis(payload,store=store)
    original_runtime=bff._execute_run
    original_store=bff.Store
    bff._execute_run=local
    bff.Store=lambda:store
    bff.app.dependency_overrides[library]=lambda:repo
    try:
        with TestClient(bff.app) as client:
            p=client.post("/api/projects",json={"title":"Measurement research demo"})
            assert p.status_code==201,p.text
            root=f"/api/projects/{p.json()['project_id']}"
            response=client.post(root+"/runs",json={"dataset":"measurements","prompt":"測定データのAuto Research"})
            assert response.status_code==201,response.text
            run=response.json()
            result=run["result"]
            aid=run["analysis_id"]
            assert result["mode"]=="demo" and result["plan"]["kind"]=="measurement_research"
            digest=sha256(fixture_bytes()).hexdigest()
            assert result["data_sha256"]==digest
            report=json.loads(store.read_bytes(f"workspaces/{aid}/metrics.json"))
            assert report==research_measurements(fixture_bytes())
            child=RunRequest(analysis_id=__import__("uuid").uuid4(),prompt="測定データを再分析",parent_analysis_id=aid,expected_data_sha256=digest)
            assert load_inputs(child,store)[0]==fixture_bytes()
            saved=client.post(root+"/bookmarks",json={"analysis_id":aid,"view":"dashboard","title":"Measurement dashboard"})
            assert saved.status_code==201,saved.text
            async def forbidden(*args):raise AssertionError("Unexpected model or runtime invocation")
            bff._execute_run=forbidden
            assert len(client.get(root).json()["runs"])==1
            assert len(client.get(root).json()["bookmarks"])==1
            for view in ("dashboard","report","slides"):
                assert client.get(f"/artifacts/{aid}/{view}/index.html").status_code==200
            print(json.dumps({"analysis_id":aid,"project_id":p.json()["project_id"],"report_summary":{k:report[k] for k in ("method_count","candidate_count","not_evaluable_count")},"status":"PASS"},ensure_ascii=False),flush=True)
    finally:
        bff._execute_run=original_runtime
        bff.Store=original_store
        bff.app.dependency_overrides.pop(library,None)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path,required=True)
    main(parser.parse_args().output)
