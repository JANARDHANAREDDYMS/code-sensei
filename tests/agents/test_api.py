from fastapi.testclient import TestClient
from codesensei_agents.api import app, dependencies
from codesensei_agents.model import OfflineModel


def test_identity_is_bound_and_result_ingestion_requires_service_key(bound, monkeypatch):
    monkeypatch.setenv("CODESENSEI_AUTH", "local")
    monkeypatch.setattr("codesensei_agents.api.dependencies", lambda: (bound.store, bound.catalog, OfflineModel()))
    try:
        with TestClient(app) as client:
            response = client.post("/assessments", json={"topics": ["Array"], "difficulties": ["easy"]})
            assert response.status_code == 201
            assert client.post("/assessments/assessment-1/next").status_code == 404
            assert client.post("/internal/execution-results", json={
                "userId": "alice", "assessmentId": "assessment-1", "questionId": "1", "submissionId": "x",
                "passed": 1, "total": 1, "executionTime": .1, "memoryKb": 10, "status": "success"}).status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_api_rejects_missing_identity_token(bound, monkeypatch):
    monkeypatch.delenv("CODESENSEI_AUTH", raising=False)
    with TestClient(app) as client:
        assert client.post("/assessments", json={"topics": ["Array"], "difficulties": ["easy"]}).status_code == 401
