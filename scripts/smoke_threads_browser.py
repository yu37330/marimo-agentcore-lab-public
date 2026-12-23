"""実ブラウザで履歴選択と分岐先リクエストを検証する。
Vite build 済みの静的 UI + 合成 API fixture を使用。AWS/LLM/実分析は実行しない。
別途 playwright と Chromium がインストール済みであること。
"""
from functools import partial
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from threading import Thread
from uuid import UUID
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
project_id = str(UUID(int=42))
# 接頭辞を区別できるUUIDを利用する。
root_id, left_id, right_id, next_id = [
    str(UUID(hex=f"{i:08x}"+"0"*24)) for i in (100,101,102,103)
]
project = {"project_id":project_id,"title":"Thread test","created_at":"2026-12-20T00:00:00Z"}
def record(aid,parent,prompt,dimension):
    return {"project_id":project_id,"analysis_id":aid,"parent_analysis_id":parent,"prompt":prompt,
            "created_at":"2026-12-20T00:00:00Z","result":{
                "analysis_id":aid,"summary":prompt,"mode":"demo",
                "plan":{"kind":"analysis","dimension":dimension},"data_sha256":"0"*64,
                "artifacts":{k:f"/artifacts/{aid}/{k}/index.html" for k in ("dashboard","report","slides")}}}
runs = [record(right_id,root_id,"Branch B","product"),record(left_id,root_id,"Branch A","lane"),record(root_id,None,"Root","equipment")]
requests = []
errors = []

class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

def main():
    assert (ROOT/"frontend/dist/index.html").is_file(), "npm run build first"
    server = ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,directory=str(ROOT/"frontend/dist")))
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    origin=f"http://127.0.0.1:{server.server_port}"
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True)
            page=browser.new_page(viewport={"width":1440,"height":1100})
            page.on("pageerror",lambda err: errors.append(str(err)))
            def api(route):
                path=route.request.url.removeprefix(origin)
                requests.append((route.request.method,path,route.request.post_data_json if route.request.method=="POST" else None))
                if path=="/api/projects":
                    route.fulfill(json=[project])
                elif path==f"/api/projects/{project_id}":
                    route.fulfill(json={"project":project,"runs":runs,"bookmarks":[]})
                elif path==f"/api/projects/{project_id}/runs":
                    data=route.request.post_data_json
                    child=record(next_id,data["parent_analysis_id"],data["prompt"],"equipment")
                    runs.insert(0,child)
                    route.fulfill(status=201,json=child)
                else:
                    route.fulfill(status=404,json={"detail":"not found"})
            page.route("**/api/projects**",api)
            page.route("**/artifacts/**",lambda route:route.fulfill(content_type="text/html",body="<p>saved dashboard fixture</p>"))
            page.goto(origin)
            page.locator("#project-select").select_option(project_id)
            expect(page.locator(".history-item")).to_have_count(3)
            expect(page.locator(".react-flow__node")).to_have_count(3)
            page.locator(".thread-toggle").click()
            expect(page.locator(".react-flow")).to_have_count(0)
            page.locator(".thread-toggle").click()
            expect(page.locator(".react-flow__node")).to_have_count(3)
            expect(page.locator(".react-flow__edge")).to_have_count(2)
            node=page.locator(f'.react-flow__node[data-id="{root_id}"]')
            before=len(requests)
            node.click()
            expect(page.locator(".parent-label")).to_contain_text(root_id[:8])
            expect(page.locator(".history-item.chosen")).to_contain_text("Root")
            assert len(requests)==before, "Selecting saved node must not request analysis or reload API"
            # 既存追加分析操作が選択した親を送信することを確認。
            page.locator('textarea[aria-label]').first.fill("New branch")
            page.locator("aside form").filter(has=page.locator("textarea")).locator("button").click()
            expect(page.locator(".react-flow__node")).to_have_count(4)
            expect(page.locator(".react-flow__edge")).to_have_count(3)
            expect(page.locator(".parent-label")).to_contain_text(next_id[:8])
            post=[x for x in requests if x[0]=="POST"]
            assert len(post)==1 and post[0][2]["parent_analysis_id"]==root_id, post
            page.locator(".thread-toggle").click()
            expect(page.locator(".react-flow")).to_have_count(0)
            expect(page.locator(".history-item")).to_have_count(4)
            assert not errors, errors
            browser.close()
            print("PASS: actual Chromium UI; 3 initial nodes/2 edges, select root without API calls, branch POST, 4 nodes/3 edges; list preserved; no page errors")
    finally:
        server.shutdown()
        server.server_close()

if __name__=="__main__":
    main()
