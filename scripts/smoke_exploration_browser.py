"""実BFF、実ブラウザ、保存済み合成fixtureによる自由探索の検証。

Backend venvとPlaywrightの環境が異なる場合:
python scripts/smoke_exploration_browser.py --backend-python .venv/Scripts/python.exe
Studio/AI/AWSは起動せず、既存保存先・データは変更しない。
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
PID = UUID("10000000-0000-4000-8000-000000000001")
PROD = UUID("20000000-0000-4000-8000-000000000001")
MEASURE = UUID("30000000-0000-4000-8000-000000000001")


def serve(port):
    from datetime import datetime, timezone
    import uvicorn
    from backend.main import app
    from examples.history_fixture import make_history
    from examples.measurement_fixture import fixture_bytes
    from shared.contracts import Project, AnalysisPlan, AnalysisResult, ProjectRunRequest
    from shared.project_library import ProjectLibrary
    from shared.storage import Store
    repo = ProjectLibrary(Store())
    project = Project(project_id=PID, title="Visual exploration smoke", created_at=datetime.now(timezone.utc))
    repo.store.put_record(f"projects/index/{PID}.json", project.model_dump_json().encode())
    for aid, data, kind, filename in (
        (MEASURE, fixture_bytes(), "measurement_research", "measurements.json"),
        (PROD, make_history((ROOT/"examples/sample.csv").read_bytes()), "analysis", "sample.csv"),
    ):
        result = AnalysisResult(analysis_id=aid, summary="Saved synthetic fixture",
                                plan=AnalysisPlan(kind=kind), data_sha256=sha256(data).hexdigest(),
                                artifacts={v: f"/artifacts/{aid}/{v}/index.html" for v in ("dashboard","report","slides")},
                                mode="demo")
        repo.record_run(PID, ProjectRunRequest(prompt="Saved "+kind), result)
        path = repo.store.root/"workspaces"/str(aid)/filename
        path.parent.mkdir(parents=True)
        path.write_bytes(data)
        (path.parent/"plan.json").write_text(result.plan.model_dump_json(), encoding="utf-8")
        for view in ("dashboard","report","slides"):
            artifact = repo.store.root/"artifacts"/str(aid)/view/"index.html"
            artifact.parent.mkdir(parents=True)
            artifact.write_text("<html><body>Saved synthetic artifact fixture</body></html>", encoding="utf-8")

    async def unexpected_runtime(*args):
        raise AssertionError("Visual exploration must not invoke runtime")
    import backend.main as bff
    bff._execute_run = unexpected_runtime
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_http(url, process):
    for _ in range(150):
        if process.poll() is not None:
            raise RuntimeError("Smoke server exited")
        try:
            with urllib.request.urlopen(url, timeout=.4) as response:
                if response.status == 200:
                    return
        except OSError:
            pass
        time.sleep(.1)
    raise RuntimeError("Local smoke server did not start")


def main(python):
    from playwright.sync_api import sync_playwright, expect
    assert (ROOT/"frontend/dist/index.html").is_file(), "npm run build first"
    with tempfile.TemporaryDirectory(prefix="factory-exploration-smoke-") as temp:
        port = free_port()
        origin = f"http://127.0.0.1:{port}"
        env = {k:v for k,v in os.environ.items() if not k.startswith(("AWS_","ANTHROPIC_")) and k not in
               {"ARTIFACT_BUCKET","AGENT_RUNTIME_ARN","PROJECT_LIBRARY_SCOPE","FACTORY_PROGRESS","FACTORY_LIVE_WORKBENCH","FACTORY_ITERATION_EXPORT"}}
        env.update(LOCAL_ARTIFACT_ROOT=temp, FACTORY_EXPLORER="1", AGENT_MODE="demo", ARTIFACT_ORIGIN=origin)
        process = subprocess.Popen([python,"-m","scripts.smoke_exploration_browser","--serve","--port",str(port)], cwd=ROOT, env=env)
        try:
            wait_http(origin+"/health", process)
            with sync_playwright() as p:
                browser=p.chromium.launch(headless=True)
                page=browser.new_page(viewport={"width":1500,"height":1100},accept_downloads=True)
                errors,requests=[],[]
                page.on("pageerror",lambda err:errors.append(str(err)))
                page.on("request",lambda req:requests.append((req.method,req.url)))
                page.goto(origin)
                page.locator("#project-select").select_option(str(PID))
                expect(page.locator(".history-item")).to_have_count(2)
                expect(page.get_by_role("button",name="自由探索",exact=True)).to_be_visible()
                initial=page.request.get(origin+f"/api/projects/{PID}").json()
                assert not any("/exploration/" in url for _,url in requests)
                assert not any("ExplorationPanel-" in url for _,url in requests)
                page.locator(".history-item").filter(has_text="Saved analysis").click()
                page.get_by_role("button",name="自由探索",exact=True).click()
                expect(page.locator(".explore-scope")).to_contain_text("120行")
                expect(page.locator(".explore-svg")).to_be_visible()
                page.get_by_label("生産日フィルター",exact=True).select_option("2026-12-19")
                expect(page.get_by_test_id("explore-overall")).to_have_text("1,291")
                # 実際のフィールドD&D操作を確認。
                chip=page.locator(".explore-chip").filter(has_text="品番")
                drop=page.locator(".explore-drop").filter(has=page.get_by_label("横軸",exact=True))
                page.locator(".explore-fields").scroll_into_view_if_needed()
                drop.scroll_into_view_if_needed()
                chip.drag_to(drop,target_position={"x":12,"y":10})
                expect(page.get_by_label("横軸",exact=True)).to_have_value("product")
                expect(page.locator(".explore-values tbody tr")).to_have_count(3)
                page.get_by_label("縦軸",exact=True).select_option("attainment")
                expect(page.get_by_test_id("explore-overall")).to_have_text("86.0667")
                expect(page.get_by_label("集計方法",exact=True)).to_have_value("ratio")
                page.get_by_role("button",name="折れ線",exact=True).click()
                expect(page.locator(".explore-svg")).to_have_attribute("aria-label", "品番 と 加重比率：計画達成率（%） の折れ線グラフ")
                page.get_by_label("系列（色分け）",exact=True).select_option("equipment")
                expect(page.locator(".explore-legend span")).to_have_count(4)
                with page.expect_download() as info:
                    page.get_by_role("button",name="探索条件・結果をJSONで保存").click()
                output=info.value.path()
                receipt=json.loads(output.read_text(encoding="utf-8"))
                assert receipt["analysis_id"]==str(PROD) and receipt["spec"]["x"]=="product"
                assert receipt["spec"]["filters"]["date"]=="2026-12-19"
                assert abs(receipt["result"]["overall"]["value"]-100*1291/1500)<1e-8
                assert receipt["data_sha256"]==next(r["result"]["data_sha256"] for r in initial["runs"] if r["analysis_id"]==str(PROD))
                # 別のRunを選んだ時に以前の探索データ/条件を持ち越さない。
                page.locator(".history-item").filter(has_text="Saved measurement_research").click()
                expect(page.locator(".explore-panel")).to_have_count(0)
                page.get_by_role("button",name="自由探索",exact=True).click()
                expect(page.locator(".explore-scope")).to_contain_text("60行")
                page.get_by_label("測定日フィルター",exact=True).select_option("2026-12-19")
                page.get_by_label("設備フィルター",exact=True).select_option("A")
                expect(page.get_by_test_id("explore-overall")).to_have_text("12.0455")
                page.get_by_label("探索データの種類",exact=True).select_option("cycles")
                expect(page.locator(".explore-scope")).to_contain_text("720行")
                expect(page.get_by_label("集計方法",exact=True)).to_have_value("mean")
                expect(page.get_by_role("button",name="散布図",exact=True)).to_be_disabled()
                page.get_by_label("探索データの種類",exact=True).select_option("sensors")
                expect(page.locator(".explore-scope")).to_contain_text("720行")
                page.get_by_role("button",name="散布図",exact=True).click()
                expect(page.locator(".explore-svg circle")).to_have_count(720)
                assert "scatter" in page.locator(".explore-summary").inner_text() or "有効点" in page.locator(".explore-summary").inner_text()
                expect(page.locator(".explore-summary")).to_contain_text("720")
                assert page.request.get(origin+f"/api/projects/{PID}").json()==initial
                assert not [r for r in requests if r[0]=="POST"],requests
                assert not [r for r in requests if not r[1].startswith((origin,"blob:","data:"))],requests
                assert not errors,errors
                browser.close()
                print("PASS: real Chromium + BFF; lazy tab, production filter/drag/drop/weighted ratio/line/series/JSON, quality/cycle/sensor scatter, unchanged saved runs, zero POST/remote requests/JS errors")
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--serve",action="store_true")
    parser.add_argument("--port",type=int)
    parser.add_argument("--backend-python",default=sys.executable)
    args=parser.parse_args()
    if args.serve:
        serve(args.port)
    else:
        main(str(Path(args.backend_python).resolve()))
