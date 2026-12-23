"""実ブラウザとBFFで探索→共同分析→承認付き追加検証の引継ぎを確認。
既存Runは合成fixture。LLM、Studio CLI、AWSは実行しない。
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from scripts.smoke_exploration_browser import ROOT,PID,PROD,MEASURE,free_port,wait_http

def main(python):
    from playwright.sync_api import sync_playwright,expect
    assert (ROOT/"frontend/dist/index.html").is_file()
    with tempfile.TemporaryDirectory(prefix="factory-handoff-smoke-") as temp:
        port=free_port(); origin=f"http://127.0.0.1:{port}"
        env={k:v for k,v in os.environ.items() if not k.startswith(("AWS_","ANTHROPIC_")) and k not in
             {"ARTIFACT_BUCKET","AGENT_RUNTIME_ARN","PROJECT_LIBRARY_SCOPE","FACTORY_PROGRESS","FACTORY_LIVE_WORKBENCH","FACTORY_ITERATION_EXPORT"}}
        env.update(LOCAL_ARTIFACT_ROOT=temp,FACTORY_EXPLORER="1",AGENT_MODE="demo",ARTIFACT_ORIGIN=origin)
        process=subprocess.Popen([python,"-m","scripts.smoke_exploration_browser","--serve","--port",str(port)],cwd=ROOT,env=env)
        try:
            wait_http(origin+"/health",process)
            with sync_playwright() as p:
                browser=p.chromium.launch(headless=True)
                page=browser.new_page(viewport={"width":1500,"height":1100},accept_downloads=True)
                errors=[]; requests=[]
                page.on("pageerror",lambda err:errors.append(str(err)))
                page.on("request",lambda req:requests.append((req.method,req.url,req.post_data_json if req.method=="POST" else None)))
                page.goto(origin)
                page.locator("#project-select").select_option(str(PID))
                expect(page.locator(".history-item")).to_have_count(2)
                initial=page.request.get(origin+f"/api/projects/{PID}").json()
                page.locator(".history-item").filter(has_text="Saved measurement_research").click()
                page.get_by_role("button",name="自由探索",exact=True).click()
                expect(page.locator(".explore-scope")).to_contain_text("60行")
                page.get_by_label("測定日フィルター",exact=True).select_option("2026-12-19")
                page.get_by_label("設備フィルター",exact=True).select_option("A")
                expect(page.get_by_test_id("explore-overall")).to_have_text("12.0455")
                page.get_by_role("button",name="共同分析に引き継ぐ",exact=True).click()
                expect(page.locator(".explore-handoff")).to_contain_text("未保存")
                assert not [r for r in requests if r[0]=="POST"]
                page.get_by_label("調査名",exact=True).fill("品質探索の検証")
                page.get_by_role("button",name="共同分析を開始",exact=True).click()
                expect(page.locator(".inv-source")).to_contain_text("品質探索の検証")
                page.get_by_label("探索の気付き",exact=True).fill("設備Aの不良率が高い。過去の基準と比較したい。")
                page.get_by_role("button",name="探索結果を証拠として登録",exact=True).click()
                expect(page.locator(".explore-handoff")).to_have_count(0)
                expect(page.locator(".inv-evidence")).to_contain_text("自由探索を再計算")
                case=page.request.get(origin+f"/api/projects/{PID}/investigations").json()[0]
                iid=case["investigation_id"]
                path=origin+f"/api/projects/{PID}/investigations/{iid}"
                detail=page.request.get(path).json()
                e=detail["events"][0]
                assert e["action"]["kind"]=="attach_exploration"
                assert e["action"]["analysis_id"]==str(MEASURE)
                assert e["evidence"]["facts"]["result"]["overall"]["value"]==100*53/440
                assert e["action"]["spec"]["filters"]=={"day":"2026-12-19","equipment":"A"}
                # 保存条件を復元してから同じ調査へ戻る。
                page.get_by_role("button",name="保存した探索条件で開く",exact=True).click()
                expect(page.get_by_label("測定日フィルター",exact=True)).to_have_value("2026-12-19")
                expect(page.get_by_label("設備フィルター",exact=True)).to_have_value("A")
                expect(page.get_by_test_id("explore-overall")).to_have_text("12.0455")
                page.get_by_role("button",name="共同分析",exact=True).click()
                page.get_by_label("保存済みの調査",exact=True).select_option(iid)
                expect(page.locator(".inv-evidence")).to_contain_text("自由探索を再計算")
                page.get_by_label("追加検証の起点",exact=True).select_option(e["event_id"])
                expect(page.get_by_label("共同分析の依頼",exact=True)).to_have_value("設備Aの不良率を過去基準と比較して")
                page.get_by_role("button",name="AIに分析計画を提案してもらう",exact=True).click()
                expect(page.locator(".iteration-loop")).to_contain_text("起点：自由探索証拠")
                page.get_by_label("分析計画の確認理由",exact=True).fill("対象設備と手法を確認")
                page.get_by_role("button",name="この計画を承認",exact=True).click()
                expect(page.locator(".iteration-loop")).to_contain_text("承認済み・未実行")
                expect(page.get_by_role("button",name="承認済みNotebookを実行",exact=True)).to_be_disabled()
                updated=page.request.get(path).json()
                assert updated["revision"]==3
                assert updated["events"][1]["action"]["evidence_id"]==e["event_id"]
                assert updated["events"][1]["proposal"]["analysis"]["equipment"]=="A"
                assert updated["events"][2]["action"]["decision"]=="approve"
                assert page.request.get(origin+f"/api/projects/{PID}").json()==initial
                assert len([r for r in requests if r[0]=="POST"])==4,requests
                assert not [r for r in requests if r[0]=="POST" and (r[1].endswith("/runs") or r[1].endswith("/iterations"))]
                assert not [r for r in requests if not r[1].startswith((origin,"blob:","data:"))]
                assert not errors,errors
                browser.close()
                print("PASS: Chromium + BFF exploration handoff; explicit save; server recompute 53/440; restore filters; linked proposal and approval; no runtime/Notebook invocation; original runs unchanged")
        finally:
            process.terminate()
            try:process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill();process.wait(timeout=5)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--backend-python",default=sys.executable)
    args=parser.parse_args()
    main(str(Path(args.backend_python).resolve()))
