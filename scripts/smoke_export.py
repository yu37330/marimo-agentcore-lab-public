"""AWSを使わず、実際のStudio exportとBFF配信を確認する。"""
import asyncio
from uuid import uuid4
from fastapi.testclient import TestClient
from agentcore.exporter import run_analysis
from backend.main import app
from shared.contracts import RunRequest
from shared.storage import ROOT

result = asyncio.run(run_analysis(RunRequest(analysis_id=uuid4(), prompt="設備別に分析")))
client = TestClient(app)
for view, url in result.artifacts.items():
    response = client.get(url)
    assert response.status_code == 200, (view, response.status_code)
    assert "text/html" in response.headers["content-type"]
    print(view, response.status_code, len(response.content))
# 本当にPDFファイルが含まれ、BFF経由で取得できることを確認。
root = ROOT / "artifacts" / str(result.analysis_id) / "report"
pdfs = list(root.rglob("*.pdf"))
assert pdfs, "Studio did not produce a PDF"
for pdf in pdfs:
    response = client.get(f"/artifacts/{result.analysis_id}/report/{pdf.relative_to(root).as_posix()}")
    assert response.status_code == 200
    assert response.content.startswith(b"%PDF-")
    print("PDF", response.status_code, len(response.content))
print(result.model_dump_json())
