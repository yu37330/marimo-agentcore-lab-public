"""信頼済みローカルLensラボの完了記録から子バージョンを生成。HTTPで任意pathを受け付けない。"""
import argparse
import json
from hashlib import sha256
from pathlib import Path
from uuid import UUID,uuid5,NAMESPACE_URL
from shared.contracts import AnalysisPlan,RunRequest,ProjectRunRequest,RevisionLineage
from shared.project_library import ProjectLibrary
from shared.storage import Store,PUBLIC_VIEWS
from shared.revision_recipe import recipe_digest
from agentcore.exporter import load_inputs,build_and_publish
from scripts.lens_revision_lab import verify_input,source_for,cell_body,same_code
from examples.lens_revision_engine import focus_for_request,revise_report
from examples.measurement_engine import research_measurements
from shared.template_library import require_local

def import_revision(repo,pid,parent_id,work):
    require_local(repo)
    parent=repo.run(pid,parent_id)
    if not parent.result.plan or parent.result.plan.kind!="measurement_research" or not parent.result.data_sha256:
        raise ValueError("Measurement parent required")
    verify_input(work)
    origin=json.loads((work/"origin.json").read_bytes())
    if origin["parent_workspace"]!=str(parent_id):
        raise ValueError("Lens workspace does not identify this parent")
    blob=(work/"revision.json").read_bytes()
    if len(blob)>256_000:
        raise ValueError("Receipt exceeds budget")
    record=json.loads(blob)
    focus=focus_for_request(record["note"])
    channel=record["channel"]
    rev=record["request_revision"]
    if (record["live_verified"] is not True or record["focus"]!=focus or channel not in ("chat","selection") or
        not isinstance(record["request_id"],str) or not record["request_id"] or type(rev) is not int or rev<0 or
        record["receipt"]["resolved"]!=rev+(channel=="selection") or
        (record["selection_id"]!=record["request_id"] if channel=="selection" else record["selection_id"] is not None)):
        raise ValueError("Invalid local Lens completion receipt")
    if not same_code(cell_body((work/"analysis.py").read_text(encoding="utf-8")),cell_body(source_for(work,focus))):
        raise ValueError("Saved focus cell differs from trusted revision")
    digest=sha256(blob).hexdigest()
    aid=uuid5(NAMESPACE_URL,f"factory-lens-import-v1:{pid}:{parent_id}:{digest}")
    recipe=recipe_digest()
    req=RunRequest(analysis_id=aid,prompt=record["note"],parent_analysis_id=parent_id,
        expected_data_sha256=parent.result.data_sha256,quality_focus=focus,expected_recipe_sha256=recipe)
    data,_=load_inputs(req,repo.store)
    if data!=(work/"measurements.json").read_bytes() or record["data_sha256"]!=sha256(data).hexdigest() or record["report"]!=revise_report(research_measurements(data),focus):
        raise ValueError("Receipt and parent data do not match")
    lineage=RevisionLineage(source="lens_import",lens_request_id=record["request_id"],receipt_sha256=digest)
    try:
        existing=repo.run(pid,aid)
    except FileNotFoundError:
        pass
    else:
        if existing.lineage!=lineage or existing.parent_analysis_id!=parent_id:
            raise ValueError("Import identity mismatch")
        return existing
    # 同じローカル記録の二重実行を防止。途中停止時は人が確認する。
    repo.store.put_record(f"projects/{pid}/revision-imports/{aid}.json",json.dumps({"receipt_sha256":digest,"parent":str(parent_id)}).encode())
    plan=AnalysisPlan(kind="measurement_research",quality_focus=focus)
    result=build_and_publish(req,plan,data,repo.store,mode="demo")
    if (result.analysis_id!=aid or result.plan!=plan or result.recipe_sha256!=recipe or
        result.data_sha256!=sha256(data).hexdigest() or result.mode!="demo" or set(result.artifacts)!=PUBLIC_VIEWS):
        raise ValueError("Revision publication provenance mismatch")
    repo.store.put_record(f"workspaces/{aid}/lens_receipt.json",blob)
    return repo.record_run(pid,ProjectRunRequest(prompt=req.prompt,parent_analysis_id=parent_id),result,lineage=lineage)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--store-root",type=Path,required=True)
    p.add_argument("--project-id",type=UUID,required=True)
    p.add_argument("--parent-analysis-id",type=UUID,required=True)
    p.add_argument("--work",type=Path,required=True)
    a=p.parse_args()
    print(import_revision(ProjectLibrary(Store(root=a.store_root)),a.project_id,a.parent_analysis_id,a.work).model_dump_json())
