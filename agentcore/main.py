from fastapi import FastAPI, HTTPException
from shared.contracts import RunRequest, AnalysisResult
from agentcore.exporter import run_analysis

app = FastAPI(title="marimo AgentCore runtime")

@app.get("/ping")
def ping():
    return {"status": "Healthy"}

@app.post("/invocations", response_model=AnalysisResult)
async def invoke(request: RunRequest):
    try:
        return await run_analysis(request)
    except ValueError as exc:
        # 入力契約違反。実行ログや内部ファイルはレスポンスに含めない。
        raise HTTPException(422, "Invalid or unsupported analysis request") from exc
