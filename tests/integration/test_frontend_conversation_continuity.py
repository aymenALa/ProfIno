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
    assert "listConversations" in client_source
    assert 'aria-label="Conversation history"' in workspace_source
    assert "ConversationListItem" in client_source
    assert "conversation.title" in workspace_source
    assert "deleteConversation" in client_source
    assert "Confirm deletion" in workspace_source
    assert "Deleting…" in workspace_source
    assert "setMessages([])" in workspace_source
    assert "onSelectionChange([])" in workspace_source
    assert "safeConversationDeleteErrorMessage" in client_source
    assert "renameConversation" in client_source
    assert "Rename" in workspace_source
    assert "Saving…" in workspace_source
    assert "Conversation title" in workspace_source
    assert "safeConversationRenameErrorMessage" in client_source
    assert "normalizeConversationSearchText" in client_source
    assert "conversationMatchesSearch" in client_source
    assert "conversation-history-search" in workspace_source
    assert "Search conversation history" in workspace_source
    assert "Clear conversation search" in workspace_source
    assert "No conversations match your search." in workspace_source
    assert "conversation.id === conversationId || conversationMatchesSearch" in workspace_source
    assert "owner_id" not in client_source
    assert "access_token" not in client_source
    assert "refresh_token" not in client_source
    assert "owner" not in client_source
