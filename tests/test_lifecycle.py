from io import BytesIO
from uuid import uuid4
from unittest.mock import Mock
from fastapi.testclient import TestClient
import backend.main as bff
from shared.contracts import RunRequest, AnalysisResult
from shared.storage import Store, safe_key

def test_agentcore_stop_after_response(monkeypatch):
    import boto3
    run = RunRequest(analysis_id=uuid4(), prompt="demo")
    result = AnalysisResult(analysis_id=run.analysis_id, summary="ok", artifacts={}, mode="demo")
    client = Mock()
    client.invoke_agent_runtime.return_value = {"response": BytesIO(result.model_dump_json().encode())}
    monkeypatch.setattr(boto3, "client", lambda *args, **kwargs: client)
    arn = "arn:aws:bedrock-agentcore:example:000000000000:runtime/demo"
    assert bff.invoke_aws(run, arn) == result
    invoked = client.invoke_agent_runtime.call_args.kwargs
    client.stop_runtime_session.assert_called_once_with(agentRuntimeArn=arn, runtimeSessionId=invoked["runtimeSessionId"])

def test_artifact_read_does_not_call_agent(monkeypatch, tmp_path):
    import boto3
    client = Mock(side_effect=AssertionError("AWS calls are not allowed"))
    monkeypatch.setattr(boto3, "client", client)
    store = Store(root=tmp_path)
    monkeypatch.setattr(bff, "Store", lambda: store)
    analysis_id = uuid4()
    file = tmp_path / "source.js"
    file.write_text("export const x=1;")
    store.put(safe_key(analysis_id, "dashboard", "assets/main.js"), file)
    response = TestClient(bff.app).get(f"/artifacts/{analysis_id}/dashboard/assets/main.js")
    assert response.status_code == 200
    assert response.text == "export const x=1;"
    assert "javascript" in response.headers["content-type"]
    client.assert_not_called()
