"""統合UIの実ブラウザ結合。保存済み合成fixtureとStudioのテストダブルを使用。"""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from scripts.smoke_exploration_browser import ROOT,PID,PROD,free_port,wait_http


def serve(port):
    from backend import workspace as w
    from tests.test_unified_workspace import fake_export
    w.render_available=lambda:True
    w.render=fake_export([])
    from scripts.smoke_exploration_browser import serve as original
    original(port)


def main(python, screenshot_dir=None):
    from playwright.sync_api import sync_playwright,expect
    out=Path(screenshot_dir) if screenshot_dir else None
    if out:out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="factory-unified-smoke-") as temp:
        port=free_port();origin=f"http://127.0.0.1:{port}"
        env={k:v for k,v in os.environ.items() if not k.startswith(("AWS_","ANTHROPIC_")) and k not in
             {"ARTIFACT_BUCKET","AGENT_RUNTIME_ARN","PROJECT_LIBRARY_SCOPE","FACTORY_PROGRESS","FACTORY_LIVE_WORKBENCH","FACTORY_ITERATION_EXPORT"}}
        env.update(LOCAL_ARTIFACT_ROOT=temp,FACTORY_EXPLORER="1",AGENT_MODE="demo",ARTIFACT_ORIGIN=origin)
        process=subprocess.Popen([python,"-m","scripts.smoke_unified_workspace","--serve","--port",str(port)],cwd=ROOT,env=env)
        try:
            wait_http(origin+"/health",process)
            with sync_playwright() as p:
                browser=p.chromium.launch(headless=True)
                page=browser.new_page(viewport={"width":1500,"height":1350})
                errors=[]; posts=[]
                page.on("pageerror",lambda err:errors.append(str(err)))
                page.on("request",lambda req:posts.append(req.url) if req.method=="POST" else None)
                page.goto(origin)
                page.locator("#project-select").select_option(str(PID))
                expect(page.locator(".history-item")).to_have_count(2)
                page.locator(".history-item").filter(has_text="Saved analysis").click()
                expect(page.locator(".react-flow__node")).to_have_count(2)
                page.get_by_label("対話の目的",exact=True).select_option("visual")
                page.get_by_label("分析指示",exact=True).fill("品番別の計画達成率を棒グラフで表示して")
                page.get_by_role("button",name="表示条件を変更",exact=True).click()
                expect(page.get_by_label("横軸",exact=True)).to_have_value("product")
                expect(page.get_by_label("縦軸",exact=True)).to_have_value("attainment")
                expect(page.locator(".unified-message")).to_contain_text("元のNotebookは変更していません")
                page.get_by_label("生産日フィルター",exact=True).select_option("2026-12-19")
                expect(page.get_by_test_id("explore-overall")).to_have_text("86.0667")
                assert not posts
                if out:page.screenshot(path=str(out/"01-unified-analysis.png"))
                page.get_by_role("button",name="共同分析に引き継ぐ",exact=True).click()
                expect(page.locator(".explore-panel")).to_be_visible()
                expect(page.locator(".explore-handoff")).to_be_visible()
                page.get_by_label("調査名",exact=True).fill("生産未達の調査")
                page.get_by_role("button",name="共同分析を開始",exact=True).click()
                expect(page.locator(".inv-source")).to_contain_text("生産未達の調査")
                page.get_by_role("button",name="探索結果を証拠として登録",exact=True).click()
                expect(page.locator(".inv-evidence")).to_be_visible()
                page.get_by_label("ワークスペース保存名",exact=True).fill("当日の生産未達")
                page.get_by_role("button",name="現在の分析を保存",exact=True).click()
                expect(page.get_by_text("当日の生産未達",exact=True)).to_be_visible()
                # 保存後に追加の計画提案を登録し、旧版を復元して差異を確認。
                page.get_by_role("button",name="分析ツールを開く",exact=True).click()
                page.get_by_label("対話の目的",exact=True).select_option("proposal")
                page.get_by_label("分析指示",exact=True).fill("設備別に生産未達を深掘りして")
                page.get_by_role("button",name="追加検証へ",exact=True).click()
                expect(page.get_by_label("共同分析の依頼",exact=True)).to_have_value("設備別に生産未達を深掘りして")
                page.get_by_label("追加検証の起点",exact=True).select_option(index=1)
                page.get_by_role("button",name="AIに分析計画を提案してもらう",exact=True).click()
                expect(page.locator(".iteration-loop")).to_contain_text("承認待ち")
                if out:page.screenshot(path=str(out/"02-unified-investigation.png"))
                page.get_by_role("button",name="過去の分析を開く",exact=True).click()
                expect(page.locator(".archive-view")).to_contain_text("調査版 1")
                expect(page.locator(".archive-view .inv-event")).to_have_count(1)
                expect(page.get_by_label("横軸",exact=True)).to_have_value("product")
                expect(page.get_by_label("生産日フィルター",exact=True)).to_have_value("2026-12-19")
                if out:page.screenshot(path=str(out/"03-historical-workspace.png"))
                page.get_by_role("button",name="続きから分析（現在の調査版を開く）",exact=True).click()
                expect(page.locator(".iteration-loop")).to_contain_text("承認待ち")
                # 新しいデータへの再実行: 既存プラン・別データ・比較表示。
                page.get_by_role("button",name="選択中の分析を最新データで再実行",exact=True).click()
                expect(page.locator(".asset-replay")).to_contain_text("92.53%")
                page.get_by_role("button",name="確認して再実行",exact=True).click()
                expect(page.locator(".history-item.chosen")).to_contain_text("別データ再実行")
                expect(page.locator(".react-flow__edge")).to_have_count(1)
                expect(page.locator(".unified-dialogue")).to_contain_text("保存済みの新旧データ比較")
                project=page.request.get(origin+f"/api/projects/{PID}").json()
                replay=next(r for r in project["runs"] if r.get("origin",{} ) and r["origin"]["kind"]=="replay")
                assert replay["origin"]["source_id"]==str(PROD) and replay["parent_analysis_id"] is None
                if out:page.screenshot(path=str(out/"04-replay.png"))
                # 実際の固定監視を実行し、監視IDを持つ分析として取り込む。
                page.get_by_role("button",name="異常監視",exact=True).click()
                expect(page.locator("#detector")).to_be_enabled()
                page.get_by_role("button",name="監視を1回実行",exact=True).click()
                expect(page.get_by_role("button",name="この監視結果から分析を開始",exact=True)).to_be_enabled()
                if out:page.screenshot(path=str(out/"05-monitoring.png"))
                page.get_by_role("button",name="この監視結果から分析を開始",exact=True).click()
                expect(page.locator(".history-item.chosen")).to_contain_text("監視起点")
                expect(page.locator(".react-flow__node")).to_have_count(4)
                project=page.request.get(origin+f"/api/projects/{PID}").json()
                monitor=next(r for r in project["runs"] if r.get("origin") and r["origin"]["kind"]=="monitor")
                checks=page.request.get(origin+"/api/monitoring/checks").json()
                assert monitor["origin"]["source_id"]==checks[0]["check_id"]
                assert monitor["result"]["data_sha256"]==checks[0]["data_sha256"]
                assert not errors,errors
                assert len([u for u in posts if u.endswith("/replay")])==1
                assert len([u for u in posts if u.endswith("/monitor-import")])==1
                assert not any(u.endswith("/iterations") for u in posts)
                browser.close()
                print("PASS: unified UI visual intent, exact historical view and resume, replay preview/registration and separate graph edge, monitor-to-analysis lineage; real BFF/calculations, Studio renderer test double")
        finally:
            process.terminate()
            try:process.wait(timeout=10)
            except subprocess.TimeoutExpired:process.kill();process.wait(timeout=5)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--serve",action="store_true")
    parser.add_argument("--port",type=int)
    parser.add_argument("--backend-python",default=sys.executable)
    parser.add_argument("--screenshot-dir")
    args=parser.parse_args()
    if args.serve:serve(args.port)
    else:main(str(Path(args.backend_python).resolve()),args.screenshot_dir)
