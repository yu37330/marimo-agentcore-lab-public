"""実BFF/Runtime HTTP・SSE・Chromiumの結合試験（合成データ、Studio出力だけfixture）。

Run: python scripts/smoke_progress_browser.py --backend-python .venv/Scripts/python.exe
Browser側Pythonにはplaywright/Chromiumが必要。AWSやLLMは使用しない。
"""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def serve(kind, port):
    import uvicorn
    if kind == "runtime":
        from agentcore import exporter
        # 実際の計算・入力読込・保存・進捗フックを使用。Studio CLIだけ置換する。
        def export_fixture(work, selected, **kwargs):
            time.sleep(6)
            for view in exporter.STARTERS:
                target = work / "dist" / view
                target.mkdir(parents=True)
                (target / "index.html").write_text("<html>synthetic smoke fixture</html>", encoding="utf-8")

        def verify_fixture(work, selected, rows, computed):
            assert computed["planned"] > 0
            assert all((work / "dist" / view / "index.html").is_file() for view in exporter.STARTERS)

        exporter.export_views = export_fixture
        exporter.verify_exports = verify_fixture
        from agentcore.main import app
    else:
        from backend.main import app
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_http(url, processes):
    for _ in range(150):
        if any(p.poll() is not None for p in processes):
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

    assert (ROOT / "frontend" / "dist" / "index.html").is_file(), "npm run build first"
    processes = []
    with tempfile.TemporaryDirectory(prefix="factory-progress-smoke-") as temp:
        runtime_port = free_port()
        bff_port = free_port()
        while bff_port == runtime_port:
            bff_port = free_port()
        origin = f"http://127.0.0.1:{bff_port}"
        runtime = f"http://127.0.0.1:{runtime_port}"
        env = {key: val for key, val in os.environ.items()
               if not key.startswith(("AWS_", "ANTHROPIC_")) and key not in
               {"ARTIFACT_BUCKET","AGENT_RUNTIME_ARN","PROJECT_LIBRARY_SCOPE","FACTORY_LIVE_WORKBENCH","FACTORY_ITERATION_EXPORT"}}
        env.update(LOCAL_ARTIFACT_ROOT=temp, FACTORY_PROGRESS="1", AGENT_MODE="demo",
                   LOCAL_AGENT_URL=runtime, ARTIFACT_ORIGIN=origin)
        # Smoke用の一時保存先とloopbackのみ。既存サーバー/データを変更しない。
        try:
            for kind, port in (("runtime", runtime_port), ("bff", bff_port)):
                processes.append(subprocess.Popen(
                    [python, "-m", "scripts.smoke_progress_browser", "--serve", kind, "--port", str(port)],
                    cwd=ROOT, env=env))
            wait_http(runtime + "/ping", processes)
            wait_http(origin + "/health", processes)
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                page = browser.new_page(viewport={"width": 1440, "height": 1100})
                errors, posts = [], []
                page.on("pageerror", lambda err: errors.append(str(err)))
                page.on("request", lambda req: posts.append(req.url) if req.method == "POST" else None)
                project = page.request.post(origin + "/api/projects", data={"title": "Progress smoke"}).json()
                pid = project["project_id"]
                page.goto(origin)
                expect(page.locator(".analysis-progress")).to_be_visible()
                page.locator("#project-select").select_option(pid)
                page.locator("aside form").filter(has=page.locator("textarea")).locator("button").click()
                expect(page.locator(".progress-events")).to_contain_text("分析計算を完了", timeout=10000)
                expect(page.locator(".progress-status")).not_to_contain_text("完了・履歴に保存済み")
                job = page.evaluate("JSON.parse(sessionStorage.getItem('factory-ai-studio-progress-v1'))")
                assert job["projectId"] == pid
                # 開いていたSSEを切断し、同じジョブを再読込後に観測。
                page.reload()
                expect(page.locator("#project-select")).to_have_value(pid)
                expect(page.locator(".progress-status")).to_contain_text("完了・履歴に保存済み", timeout=25000)
                expect(page.locator(".history-item")).to_have_count(1)
                expect(page.locator(".history-item.chosen")).to_contain_text(job["jobId"][:8])
                expect(page.locator(".progress-events li")).to_have_count(10)
                status_url = origin + f"/api/projects/{pid}/analysis-jobs/{job['jobId']}"
                status = page.request.get(status_url).json()
                assert status["status"] == "completed"
                assert [e["seq"] for e in status["events"]] == list(range(1,11))
                assert len([url for url in posts if "/analysis-jobs/" in url]) == 1, posts
                assert not any(url.endswith("/runs") for url in posts), posts
                assert len(page.request.get(origin + f"/api/projects/{pid}").json()["runs"]) == 1
                assert len(list((Path(temp) / "analysis-jobs").glob("*/claim.json"))) == 1
                assert not errors, errors
                # 完了後も再読込で同じ分析・完了状態が復元される。
                page.reload()
                expect(page.locator(".progress-status")).to_contain_text("完了・履歴に保存済み")
                expect(page.locator(".history-item.chosen")).to_contain_text(job["jobId"][:8])
                page.get_by_role("button", name="進捗を閉じる").click()
                expect(page.locator(".progress-events li")).to_have_count(0)
                assert not errors, errors
                browser.close()
                print("PASS: real loopback BFF + Runtime HTTP + SSE + Chromium; reload mid-run and after completion; 10 real boundary events, one claim/run/POST, no duplicate run or JS errors; Studio export/verify fixtures")
        finally:
            for process in processes:
                process.terminate()
            for process in processes:
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--serve", choices=("runtime", "bff"))
    parser.add_argument("--port", type=int)
    parser.add_argument("--backend-python", default=sys.executable)
    args = parser.parse_args()
    if args.serve:
        serve(args.serve, args.port)
    else:
        main(str(Path(args.backend_python).resolve()))
