from fastapi.testclient import TestClient

from apps.api.app.main import app


client = TestClient(app)


def test_health_response_shape_and_status() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["service"] == "profino-api"
    assert isinstance(response.json()["request_id"], str)
    assert response.headers["x-request-id"] == response.json()["request_id"]


def test_ready_response_shape_and_status() -> None:
    response = client.get("/ready", headers={"x-request-id": "test-task-2"})

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "service": "profino-api",
        "request_id": "test-task-2",
        "checks": {"application": "ok", "external_dependencies": "not_configured"},
    }
