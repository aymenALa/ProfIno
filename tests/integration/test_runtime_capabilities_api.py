from __future__ import annotations

from fastapi.testclient import TestClient
from pydantic import SecretStr

from apps.api.app.config import Settings
from apps.api.app.main import app


def _get_capabilities(settings: Settings):
    original = app.state.settings
    app.state.settings = settings
    try:
        with TestClient(app) as client:
            return client.get("/api/v1/runtime/capabilities", headers={"x-request-id": "runtime-check"})
    finally:
        app.state.settings = original


def test_runtime_capabilities_report_native_default_without_provider_calls() -> None:
    response = _get_capabilities(Settings(_env_file=None))
    assert response.status_code == 200
    payload = response.json()
    assert payload["request_id"] == "runtime-check"
    assert [runtime["name"] for runtime in payload["runtimes"]] == ["native", "anythingllm", "hybrid", "educational_tree"]
    assert payload["runtimes"][0] == {
        "name": "native",
        "display_label": "ProfIno Native",
        "configured": True,
        "enabled": True,
        "available": True,
        "default": True,
        "reason": None,
    }
    assert payload["runtimes"][1]["reason"] == "not_configured"
    assert payload["runtimes"][2]["reason"] == "not_implemented"
    educational = payload["runtimes"][3]
    assert educational == {
        "name": "educational_tree",
        "display_label": "Educational Professor",
        "configured": False,
        "enabled": False,
        "available": False,
        "default": False,
        "reason": "not_configured",
    }
    assert "endpoint" not in response.text
    assert "workspace_slug" not in response.text
    assert "api_key" not in response.text


def test_runtime_capabilities_distinguish_incomplete_and_configured_anythingllm() -> None:
    incomplete = _get_capabilities(Settings(_env_file=None, runtime_provider="anythingllm"))
    assert incomplete.status_code == 200
    anything = next(runtime for runtime in incomplete.json()["runtimes"] if runtime["name"] == "anythingllm")
    assert anything["enabled"] is True
    assert anything["configured"] is False
    assert anything["available"] is False
    assert anything["reason"] == "not_configured"

    configured = _get_capabilities(
        Settings(
            _env_file=None,
            runtime_provider="anythingllm",
            anythingllm_endpoint="http://127.0.0.1:3001",
            anythingllm_workspace_slug="profino",
            anythingllm_api_key=SecretStr("local-placeholder-only"),
        )
    )
    assert configured.status_code == 200
    anything = next(runtime for runtime in configured.json()["runtimes"] if runtime["name"] == "anythingllm")
    assert anything["configured"] is True
    assert anything["enabled"] is True
    assert anything["available"] is True
    assert anything["reason"] is None


def test_runtime_capabilities_report_enabled_educational_tree_without_sensitive_metadata() -> None:
    response = _get_capabilities(
        Settings(_env_file=None, rag_mode="educational_tree", educational_tree_enabled=True)
    )
    assert response.status_code == 200
    educational = next(runtime for runtime in response.json()["runtimes"] if runtime["name"] == "educational_tree")
    assert educational == {
        "name": "educational_tree",
        "display_label": "Educational Professor",
        "configured": True,
        "enabled": True,
        "available": True,
        "default": True,
        "reason": None,
    }
    assert "educational_tree_enabled" not in response.text
