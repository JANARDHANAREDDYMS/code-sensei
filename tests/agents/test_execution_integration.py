import hashlib
import importlib.util
import io
import json
import time
import uuid
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from codesensei_agents.api import app
from codesensei_agents.model import OfflineModel
from codesensei_agents.domain import BoundTools

ROOT = Path(__file__).resolve().parents[2]
BRIDGE_PATH = ROOT / "infrastructure/lib/executor/result-manager-stack/lambda-code/agent_results.py"
spec = importlib.util.spec_from_file_location("agent_results_test", BRIDGE_PATH)
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


@pytest.fixture
def wired(bound, monkeypatch):
    monkeypatch.setenv("CODESENSEI_AUTH", "local")
    monkeypatch.setenv("EXECUTION_QUEUE_URL", "https://sqs.example/queue")
    monkeypatch.setenv("EXECUTION_INGEST_KEY", "unit-test-shared-key")
    monkeypatch.setenv("AGENT_API_URL", "http://agent.test")
    monkeypatch.setattr("codesensei_agents.api.dependencies", lambda: (bound.store, bound.catalog, OfflineModel()))
    messages = []
    class SQS:
        def send_message(self, **kwargs):
            messages.append(json.loads(kwargs["MessageBody"]))
            return {"MessageId": "test-message"}
    monkeypatch.setattr("boto3.client", lambda *a, **kw: SQS())
    with TestClient(app) as client:
        assessment_id = client.post("/assessments", json={"topics": ["Array"], "difficulties": ["easy"], "numberOfQuestions": 1}).json()["assessmentId"]
        response = client.post(f"/assessments/{assessment_id}/next")
        assert response.status_code == 200
        qid = response.json()["questionId"]
        yield client, bound, assessment_id, qid, messages


def test_frontend_contract_to_queue_to_result_to_hint_context(wired, monkeypatch):
    client, bound, assessment_id, qid, messages = wired
    path = f"/assessments/{assessment_id}/questions/{qid}"
    request_id = str(uuid.uuid4())
    body = {"code": "def solution(nums): return 0", "language": "python", "requestId": request_id}
    first = client.post(path + "/submissions", json=body)
    assert first.status_code == 200
    submission_id = first.json()["submissionId"]
    retry = client.post(path + "/submissions", json=body)
    assert retry.json()["submissionId"] == submission_id
    event = messages[-1]
    assert event["userID"] == "local-candidate"
    assert "signature" in event["agentExecution"]
    assert client.get(path + f"/submissions/{submission_id}").json()["status"] == "pending"
    event["executedCodeHash"] = hashlib.sha256(event.pop("userCode").encode()).hexdigest()
    event["results"] = [{"passed": True, "exec_time": .02, "mem_kb": 100, "result": "candidate output", "expected_output": "HIDDEN_REFERENCE"}]
    def ingest(request, timeout):
        assert request.full_url == "http://agent.test/internal/execution-results"
        response = client.post("/internal/execution-results", content=request.data, headers=dict(request.header_items()))
        assert response.status_code == 200, response.text
        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *args): pass
        return Response()
    monkeypatch.setattr(bridge.urllib.request, "urlopen", ingest)
    assert bridge.ingest_agent_result(event)["statusCode"] == 200
    # At-least-once delivery does not count an execution twice.
    assert bridge.ingest_agent_result(event)["statusCode"] == 200
    polled = client.get(path + f"/submissions/{submission_id}").json()
    assert polled["status"] == "complete" and polled["result"]["passed"] == 1
    assert "candidate output" in polled["codeOutput"]
    tools = BoundTools(bound.store, bound.catalog, "local-candidate", assessment_id, qid)
    context = tools.get_hint_context()
    assert context["code"] == body["code"] and context["result"]["passed"] == 1
    assert "HIDDEN_REFERENCE" not in json.dumps(context) and "candidate output" not in json.dumps(context)
    topic = bound.catalog.get(qid)["topics"][0]
    assert tools.get_performance_summary()["topics"][topic]["attempts"] == 1
    hint = client.post(path + "/hints", json={"prompt": "help", "requestId": str(uuid.uuid4())})
    assert hint.status_code == 200 and hint.json()["level"] == 1
    assert client.post(f"/assessments/{assessment_id}/complete").status_code == 200
    assert client.get(f"/assessments/{assessment_id}").json()["status"] == "complete"


def test_binding_tamper_and_altered_executed_code_are_rejected(wired):
    client, _, assessment_id, qid, messages = wired
    path = f"/assessments/{assessment_id}/questions/{qid}"
    client.post(path + "/submissions", json={"code": "original", "requestId": str(uuid.uuid4())})
    event = messages[0]
    event["executedCodeHash"] = hashlib.sha256(b"different code").hexdigest()
    with pytest.raises(ValueError, match="Executed code"):
        bridge.ingest_agent_result(event)
    event["agentExecution"]["binding"]["userId"] = "victim"
    with pytest.raises(ValueError, match="signature"):
        bridge.ingest_agent_result(event)


def test_submission_retry_with_different_code_and_finish_while_pending(wired):
    client, _, assessment_id, qid, _ = wired
    path = f"/assessments/{assessment_id}/questions/{qid}"
    request_id = str(uuid.uuid4())
    assert client.post(path + "/submissions", json={"code": "first", "requestId": request_id}).status_code == 200
    assert client.post(path + "/submissions", json={"code": "changed", "requestId": request_id}).status_code == 422
    assert client.post(f"/assessments/{assessment_id}/complete").status_code == 409


def test_cors_preflight_and_foreign_session_are_enforced(wired):
    client, _, _, _, _ = wired
    response = client.options("/assessments", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization,content-type"})
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert client.get("/assessments/assessment-1").status_code == 404


def test_executor_route_delivers_results_through_existing_results_manager(wired, monkeypatch):
    import sys
    import types
    client, _, assessment_id, qid, messages = wired
    path = f"/assessments/{assessment_id}/questions/{qid}"
    submitted = client.post(path + "/submissions", json={"code": "candidate program", "requestId": str(uuid.uuid4())})
    assert submitted.status_code == 200
    event = messages[0]
    monkeypatch.setenv("LAMBDA_FUNCTION_NAME", "results-manager")
    monkeypatch.setenv("USER_TABLE_NAME", "users")
    monkeypatch.setenv("ASSESSMENTS_TABLE_NAME", "assessments")
    manager_folder = BRIDGE_PATH.parent
    monkeypatch.syspath_prepend(str(manager_folder))
    monkeypatch.setitem(sys.modules, "agent_results", bridge)
    monkeypatch.setitem(sys.modules, "dynamo_schemas", types.ModuleType("dynamo_schemas"))
    monkeypatch.setitem(sys.modules, "dynamo_reader", types.ModuleType("dynamo_reader"))
    class Dynamo:
        def Table(self, name): return object()
    monkeypatch.setattr("boto3.resource", lambda *a, **k: Dynamo())
    manager_spec = importlib.util.spec_from_file_location("wired_result_manager", manager_folder / "index.py")
    manager = importlib.util.module_from_spec(manager_spec)
    manager_spec.loader.exec_module(manager)

    def ingest(request, timeout):
        response = client.post("/internal/execution-results", content=request.data, headers=dict(request.header_items()))
        assert response.status_code == 200, response.text
        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *args): pass
        return Response()
    monkeypatch.setattr(bridge.urllib.request, "urlopen", ingest)
    class Lambda:
        def invoke(self, **kwargs):
            payload = json.loads(kwargs["Payload"])
            assert "userCode" not in payload
            result = manager.handler(payload, None)
            return {"Payload": io.BytesIO(json.dumps(result).encode())}
    monkeypatch.setattr("boto3.client", lambda *a, **k: Lambda())
    helpers = types.ModuleType("helpers")
    helpers.get_question_by_id = lambda question_id: types.SimpleNamespace(testCases=["input"], testAnswers=["expected"])
    helpers.run_code_against_tests = lambda *a: [{"passed": True, "exec_time": .01, "mem_kb": 10, "result": "visible output"}]
    monkeypatch.setitem(sys.modules, "helpers", helpers)
    executor_spec = importlib.util.spec_from_file_location("wired_executor", ROOT / "infrastructure/lib/executor/code-exec-stack/executors/shared/main.py")
    executor = importlib.util.module_from_spec(executor_spec)
    executor_spec.loader.exec_module(executor)
    response = executor.app.test_client().post("/execute", json=event)
    assert response.status_code == 200, response.text
    state = client.get(path + f'/submissions/{submitted.json()["submissionId"]}').json()
    assert state["status"] == "complete"
    assert state["result"]["passed"] == 1
    assert "visible output" in state["codeOutput"]


def test_distributor_raises_when_executor_delivery_fails(monkeypatch):
    consumer_path = ROOT / "infrastructure/lib/executor/queue-stack/lambda-code/consumer/index.py"
    spec = importlib.util.spec_from_file_location("wired_consumer", consumer_path)
    consumer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(consumer)
    monkeypatch.setenv("PYTHON_SERVICE_URL", "executor.internal")
    def fail(*args, **kwargs): raise OSError("temporary downstream failure")
    monkeypatch.setattr(consumer.urllib.request, "urlopen", fail)
    with pytest.raises(OSError, match="downstream failure"):
        consumer.handler({"Records": [{"body": json.dumps({"userSelectedLanguage": "python"})}]}, None)
