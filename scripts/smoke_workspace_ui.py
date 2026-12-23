"""既存機能を残したワークスペース整理の実ブラウザ検証（合成fixture）。"""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from scripts.smoke_exploration_browser import ROOT,PID,PROD,MEASURE,free_port,wait_http


def main(python, screenshot_dir=None):
    from playwright.sync_api import sync_playwright,expect
    assert (ROOT/"frontend/dist/index.html").is_file()
    out=Path(screenshot_dir) if screenshot_dir else None
    if out:
        out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="factory-workspace-ui-") as temp:
        port=free_port();origin=f"http://127.0.0.1:{port}"
        env={k:v for k,v in os.environ.items() if not k.startswith(("AWS_","ANTHROPIC_")) and k not in
             {"ARTIFACT_BUCKET","AGENT_RUNTIME_ARN","PROJECT_LIBRARY_SCOPE","FACTORY_LIVE_WORKBENCH","FACTORY_ITERATION_EXPORT"}}
        env.update(LOCAL_ARTIFACT_ROOT=temp,FACTORY_EXPLORER="1",FACTORY_PROGRESS="1",AGENT_MODE="demo",ARTIFACT_ORIGIN=origin)
        process=subprocess.Popen([python,"-m","scripts.smoke_exploration_browser","--serve","--port",str(port)],cwd=ROOT,env=env)
        try:
            wait_http(origin+"/health",process)
            with sync_playwright() as p:
                browser=p.chromium.launch(headless=True)
                page=browser.new_page(viewport={"width":1500,"height":1100})
                errors,requests=[],[]
                page.on("pageerror",lambda error:errors.append(str(error)))
                page.on("request",lambda req:requests.append((req.method,req.url)))
                page.goto(origin)
                page.locator("#project-select").select_option(str(PID))
                expect(page.locator(".history-item")).to_have_count(2)
                initial=page.request.get(origin+f"/api/projects/{PID}").json()
                page.locator(".history-item").filter(has_text="Saved analysis").click()
                lib=page.locator(".workspace-library");tools=page.locator(".workspace-assistant")
                result=page.locator(".workspace-result")
                assert lib.bounding_box()["x"]<result.bounding_box()["x"]
                assert tools.bounding_box()["y"]>result.bounding_box()["y"]
                assert result.bounding_box()["width"]>lib.bounding_box()["width"]
                expect(page.get_by_label("分析指示",exact=True)).to_be_visible()
                expect(page.locator(".analysis-progress")).to_be_visible()
                expect(page.get_by_label("保存名",exact=True)).to_be_visible()
                page.get_by_role("button",name="レポート",exact=True).click()
                expect(page.locator('iframe[title="レポート"]')).to_be_visible()
                page.get_by_role("button",name="スライド",exact=True).click()
                expect(page.locator('iframe[title="スライド"]')).to_be_visible()
                page.get_by_role("button",name="自由探索",exact=True).click()
                expect(page.locator(".explore-scope")).to_contain_text("120行")
                page.get_by_label("生産日フィルター",exact=True).select_option("2026-12-19")
                page.get_by_label("縦軸",exact=True).select_option("attainment")
                expect(page.get_by_test_id("explore-overall")).to_have_text("86.0667")
                page.get_by_label("分析指示",exact=True).fill("設備Aの追加調査")
                height=result.bounding_box()["height"]
                page.get_by_role("button",name="分析ツールを閉じる",exact=True).click()
                expect(tools).not_to_be_visible()
                assert result.bounding_box()["height"]>height+100
                expect(page.get_by_test_id("explore-overall")).to_have_text("86.0667")
                if out:page.screenshot(path=str(out/"02-focus-mode.png"))
                page.get_by_role("button",name="分析ツールを開く",exact=True).click()
                expect(page.get_by_label("分析指示",exact=True)).to_have_value("設備Aの追加調査")
                expect(page.get_by_role("button",name="Auto Research",exact=True)).not_to_be_visible()
                page.get_by_text("分析メニュー・入力例",exact=True).click()
                page.get_by_role("button",name="異常検知",exact=True).click()
                expect(page.get_by_label("分析指示",exact=True)).to_have_value("設備別に日次異常検知して深掘り")
                page.get_by_text("分析メニュー・入力例",exact=True).click()
                page.get_by_text("新しいデータで分析",exact=True).click()
                expect(page.get_by_role("button",name="測定データ Auto Research（新規）",exact=True)).to_be_visible()
                expect(page.get_by_role("button",name="生産実績 Auto Research（新規）",exact=True)).to_be_visible()
                page.get_by_text("新しいデータで分析",exact=True).click()
                if out:page.screenshot(path=str(out/"01-analysis.png"))
                assert not [r for r in requests if r[0]=="POST"]
                page.locator(".history-item").filter(has_text="Saved measurement_research").click()
                expect(page.get_by_role("button",name="測定データを再分析",exact=True)).to_be_visible()
                page.get_by_text("Live編集・テンプレート管理",exact=True).click()
                expect(page.locator(".template-panel")).to_be_visible()
                page.locator(".history-item").filter(has_text="Saved analysis").click()
                page.get_by_role("button",name="自由探索",exact=True).click()
                expect(page.locator(".explore-scope")).to_contain_text("120行")
                page.get_by_role("button",name="共同分析に引き継ぐ",exact=True).click()
                expect(tools).not_to_be_visible()
                expect(page.locator(".explore-handoff")).to_be_visible()
                page.get_by_label("調査名",exact=True).fill("生産未達の確認")
                page.get_by_role("button",name="共同分析を開始",exact=True).click()
                expect(page.locator(".inv-source")).to_contain_text("生産未達の確認")
                page.get_by_role("button",name="探索結果を証拠として登録",exact=True).click()
                expect(page.locator(".inv-evidence")).to_be_visible()
                expect(page.locator(".inv-action-heading")).to_have_text("次の操作")
                expect(page.get_by_text("利用可能な元データ",exact=True)).not_to_be_visible()
                page.locator(".inv-context summary").first.click()
                expect(page.get_by_text("利用可能な元データ",exact=True)).to_be_visible()
                expect(page.get_by_text("仮説の状態",exact=True)).to_be_visible()
                page.locator(".inv-context summary").first.click()
                expect(page.get_by_role("button",name="改善スタジオ",exact=True)).to_be_visible()
                expect(page.get_by_role("button",name="改善知識",exact=True)).to_be_visible()
                page.get_by_label("追加検証の起点",exact=True).select_option(index=1)
                page.get_by_role("button",name="AIに分析計画を提案してもらう",exact=True).click()
                expect(page.locator(".iteration-loop")).to_contain_text("起点：自由探索証拠")
                expect(page.get_by_text("証拠ID・ハッシュの全文",exact=True).first).to_be_visible()
                page.locator(".investigation-content").evaluate("(el)=>el.scrollTop=0")
                if out:page.screenshot(path=str(out/"03-investigation.png"))
                # 小画面でも操作パネルが利用可能。外側の横スクロールを発生させない。
                page.get_by_role("button",name="分析",exact=True).click()
                page.get_by_role("button",name="自由探索",exact=True).click()
                expect(page.locator(".explore-scope")).to_contain_text("120行")
                for size in ({"width":1024,"height":900},{"width":390,"height":844}):
                    page.set_viewport_size(size)
                    expect(page.get_by_label("分析指示",exact=True)).to_be_visible()
                    expect(page.locator(".explore-panel")).to_be_visible()
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),size
                    if out:page.screenshot(path=str(out/("04-mobile.png" if size["width"]==390 else "05-tablet.png")),full_page=True)
                assert page.request.get(origin+f"/api/projects/{PID}").json()==initial
                posts=[r for r in requests if r[0]=="POST"]
                assert len(posts)==3 and not any(r[1].endswith(("/runs","/iterations")) for r in posts),posts
                assert not errors,errors
                browser.close()
                print("PASS: responsive workspace, all preserved analysis actions, focus-mode expansion, draft preservation, advanced disclosures, linked investigation and evidence, no analysis reruns")
        finally:
            process.terminate()
            try:process.wait(timeout=10)
            except subprocess.TimeoutExpired:process.kill();process.wait(timeout=5)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--backend-python",default=sys.executable)
    parser.add_argument("--screenshot-dir")
    args=parser.parse_args()
    main(str(Path(args.backend_python).resolve()),args.screenshot_dir)
