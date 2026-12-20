from fastapi.testclient import TestClient

from apps.api.app.main import app


def test_local_cors_allows_configured_origin_with_credentials() -> None:
    client = TestClient(app)

    response = client.options(
        "/api/v1/sessions/current",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "PATCH",
            "Access-Control-Request-Headers": "X-Request-ID, Content-Type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert response.headers["access-control-allow-credentials"] == "true"
    assert "PATCH" in response.headers["access-control-allow-methods"]


def test_cors_does_not_allow_unconfigured_origin() -> None:
    client = TestClient(app)

    response = client.options(
        "/api/v1/sessions/current",
        headers={
            "Origin": "https://untrusted.example",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers
