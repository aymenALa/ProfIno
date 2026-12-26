from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_runtime_selector_uses_safe_capability_contract() -> None:
    client = (ROOT / "apps" / "web" / "lib" / "runtime-client.ts").read_text(encoding="utf-8")
    chat = (ROOT / "apps" / "web" / "components" / "chat-workspace.tsx").read_text(encoding="utf-8")
    rag = (ROOT / "apps" / "web" / "lib" / "rag-client.ts").read_text(encoding="utf-8")

    assert '"/api/v1/runtime/capabilities"' in client
    assert 'id="profino-runtime"' in chat
    assert 'value="hybrid" disabled' in chat
    assert 'value="educational_tree"' in chat
    assert 'Educational Professor' in chat
    assert 'rag_mode: "educational_tree"' in chat
    assert "getRuntimeCapabilities" in chat
    assert "runtime?: RuntimeName" in rag
    assert "anythingllm_endpoint" not in client + chat + rag
    assert "workspace_slug" not in client + chat + rag
    assert "api_key" not in client + chat + rag
    assert "access_token" not in client + chat + rag
    assert "owner_id" not in client + chat + rag


def test_runtime_selector_is_disabled_during_send_or_restore() -> None:
    chat = (ROOT / "apps" / "web" / "components" / "chat-workspace.tsx").read_text(encoding="utf-8")
    assert 'disabled={sending || restoringConversation}' in chat
    assert 'aria-describedby="profino-runtime-status"' in chat
    assert "ProfIno Native" in chat
    assert "not available yet" in chat
    assert "unavailable" in chat
