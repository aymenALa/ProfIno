from __future__ import annotations

from pydantic import SecretStr

from packages.domain.runtime import AnythingLLMRuntime
from tests.contract.fixtures.anythingllm_local_server import LocalAnythingLLMCompatibleServer, MOCK_VERSION
from tests.contract.test_runtime_boundary import _request


def test_pinned_loopback_mock_matches_anythingllm_contract() -> None:
    with LocalAnythingLLMCompatibleServer() as server:
        runtime = AnythingLLMRuntime(
            endpoint=server.endpoint,
            workspace_slug="profino",
            api_key=SecretStr("local-placeholder-only"),
        )
        response = runtime.complete(_request(), request_id="local-compatibility-check")

    assert MOCK_VERSION == "1.0.0"
    assert response.content == "A bounded local compatibility answer."
    assert response.provider.provider == "anythingllm"
    assert len(response.citations) == 1
    assert response.citations[0].document_filename == "Study Notes"
    assert server.safe_request_metadata == {
        "method": "POST",
        "path": "/api/v1/workspace/profino/chat",
        "workspace_slug": "profino",
        "body_keys": ["message", "mode", "sessionId"],
        "message_length": len("What is scoped retrieval?"),
        "authorization_present": True,
        "status_code": 200,
    }
