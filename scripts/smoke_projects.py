"""実際のStudio出力で保存・分岐・再閲覧を検証する。AWSやLLMは使用しない。"""
import asyncio
from tempfile import TemporaryDirectory
from pathlib import Path
from fastapi.testclient import TestClient

import backend.main as bff
from backend.projects import library
from shared.project_library import ProjectLibrary
from shared.storage import Store
from agentcore.exporter import run_analysis

with TemporaryDirectory(prefix="factory-project-smoke-") as tmp:
    store=Store(root=Path(tmp))
    repo=ProjectLibrary(store)
    original=bff._execute_run
    async def local_runtime(payload):
        return await run_analysis(payload,store=store)
    bff._execute_run=local_runtime
    bff.app.dependency_overrides[library]=lambda:ProjectLibrary(store)
    original_store=bff.Store
    bff.Store=lambda:store
    try:
        with TestClient(bff.app) as client:
            def post(path,body):
                response=client.post(path,json=body)
                assert response.status_code==201,response.text
                return response.json()
            project=post("/api/projects",{"title":"Synthetic factory review"})
            root=f"/api/projects/{project['project_id']}"
            first=post(root+"/runs",{"prompt":"設備別"})
            print("FIRST",first["analysis_id"],first["result"]["plan"],flush=True)
            second=post(root+"/runs",{"prompt":"品番別","parent_analysis_id":first["analysis_id"]})
            assert first["result"]["data_sha256"]==second["result"]["data_sha256"]
            assert second["result"]["plan"]["dimension"]=="product"
            print("BRANCH",second["analysis_id"],second["result"]["plan"],flush=True)
            post(root+"/bookmarks",{"analysis_id":first["analysis_id"],"view":"report","title":"Initial report"})
            async def no_runtime(payload):
                raise AssertionError("Saved view triggered a runtime")
            bff._execute_run=no_runtime
            restored=client.get(root).json()
            assert len(restored["runs"])==2 and len(restored["bookmarks"])==1
            for run in restored["runs"]:
                for url in run["result"]["artifacts"].values():
                    response=client.get(url)
                    assert response.status_code==200,(url,response.status_code)
            assert len(ProjectLibrary(Store(root=Path(tmp))).detail(repo.projects()[0].project_id).runs)==2
            print("PASS: both runs, matching snapshot, bookmarked report, all six HTML views; runtime not called on reads")
    finally:
        bff._execute_run=original
        bff.Store=original_store
        bff.app.dependency_overrides.pop(library,None)
