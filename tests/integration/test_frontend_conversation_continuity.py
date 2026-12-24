from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_frontend_conversation_restore_uses_owned_history_and_safe_storage() -> None:
    client_source = (ROOT / "apps" / "web" / "lib" / "conversation-client.ts").read_text(encoding="utf-8")
    workspace_source = (ROOT / "apps" / "web" / "components" / "chat-workspace.tsx").read_text(encoding="utf-8")

    assert '`/api/v1/conversations/${encodeURIComponent(conversationId)}`' in client_source
    assert "credentials" not in client_source
    assert "getConversation(storedConversationId)" in workspace_source
    assert 'storeConversationId(response.conversation_id)' in workspace_source
    assert 'clearStoredConversationId()' in workspace_source
    assert 'Restoring your conversation' in workspace_source
    assert 'Retry loading' in workspace_source
    assert 'disabled={sending || restoringConversation}' in workspace_source
    assert 'if (!addUserMessage)' in workspace_source
    assert "access_token" not in client_source
    assert "refresh_token" not in client_source
    assert "owner" not in client_source
