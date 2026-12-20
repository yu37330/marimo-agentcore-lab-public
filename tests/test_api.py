from fastapi.testclient import TestClient
from backend.main import app
from agentcore.main import app as agent
from agentcore.planner import plan
import asyncio
from uuid import uuid4

def test_ping():
    assert TestClient(agent).get("/ping").json()["status"]=="Healthy"

def test_demo_plan():
    assert asyncio.run(plan("品番別")).dimension=="product"

def test_invalid_artifact():
    assert TestClient(app).get(f"/artifacts/{uuid4()}/notebook/analysis.py").status_code==404

def test_invalid_request():
    assert TestClient(app).post("/api/analyze",json={"prompt":""}).status_code==422
