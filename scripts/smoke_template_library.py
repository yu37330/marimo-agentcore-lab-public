"""既存の実機Lens記録を新しいローカル検証ストアへ取り込み、承認後に再実行する。"""
import argparse
import json
import shutil
from hashlib import sha256
from pathlib import Path
from uuid import UUID
from fastapi.testclient import TestClient
import backend.main as bff
from backend.projects import library
from shared.project_library import ProjectLibrary
from shared.storage import Store
from scripts.import_lens_revision import import_revision
from agentcore.exporter import run_analysis

def main(source,output,pid,parent_id,work):
    if output.exists():raise FileExistsError(output)
    shutil.copytree(source,output)
    repo=ProjectLibrary(Store(root=output))
    key=f"projects/{pid}/runs/{parent_id}.json"
    before=repo.store.read_bytes(key)
    old_html=sha256(repo.store.read_bytes(f"artifacts/{parent_id}/dashboard/index.html")).hexdigest()
    child=import_revision(repo,pid,parent_id,work)
    assert import_revision(repo,pid,parent_id,work)==child
    print("IMPORTED",child.analysis_id,child.result.recipe_sha256,flush=True)
    calls=[]
    async def local(payload):
        calls.append(payload)
        return await run_analysis(payload,repo.store)
    orig=bff._execute_run;orig_store=bff.Store
    bff._execute_run=local;bff.Store=lambda:repo.store
    bff.app.dependency_overrides[library]=lambda:repo
    try:
        with TestClient(bff.app) as client:
            path=f"/api/projects/{pid}/templates"
            draft=client.post(path,json={"title":"設備Aの品質推移","source_analysis_id":str(child.analysis_id)})
            assert draft.status_code==201,draft.text
            tid=draft.json()["version"]["template_id"]
            body={"parent_analysis_id":str(parent_id)}
            assert client.post(f"{path}/{tid}/runs",json=body).status_code==409
            assert not calls
            approved=client.post(f"{path}/{tid}/approve",json={"reviewed":True,"note":"合成データの検証結果を確認"})
            assert approved.status_code==200,approved.text
            rerun=client.post(f"{path}/{tid}/runs",json=body)
            assert rerun.status_code==201,rerun.text
            record=rerun.json();aid=record["analysis_id"]
            assert aid!=str(child.analysis_id) and record["lineage"]["template_id"]==tid
            assert record["result"]["data_sha256"]==child.result.data_sha256
            assert record["result"]["recipe_sha256"]==child.result.recipe_sha256
            assert repo.store.read_bytes(f"workspaces/{aid}/metrics.json")==repo.store.read_bytes(f"workspaces/{child.analysis_id}/metrics.json")
            assert repo.store.read_bytes(key)==before
            assert sha256(repo.store.read_bytes(f"artifacts/{parent_id}/dashboard/index.html")).hexdigest()==old_html
            for rid in (str(parent_id),str(child.analysis_id),aid):
                for view in ("dashboard","report","slides"):
                    assert client.get(f"/artifacts/{rid}/{view}/index.html").status_code==200
            assert len(calls)==1
            assert len(client.get(f"/api/projects/{pid}").json()["runs"])==3
            print(json.dumps({"project_id":str(pid),"parent":str(parent_id),"revision":str(child.analysis_id),
                "template":tid,"replay":aid,"data_sha256":child.result.data_sha256,"recipe_sha256":child.result.recipe_sha256,
                "status":"PASS"},ensure_ascii=False),flush=True)
    finally:
        bff._execute_run=orig;bff.Store=orig_store;bff.app.dependency_overrides.pop(library,None)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--source",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--project-id",type=UUID,required=True)
    p.add_argument("--parent-analysis-id",type=UUID,required=True)
    p.add_argument("--work",type=Path,required=True)
    a=p.parse_args();main(a.source,a.output,a.project_id,a.parent_analysis_id,a.work)
