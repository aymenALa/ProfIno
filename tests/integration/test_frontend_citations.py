from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_frontend_citations_are_safe_ordered_and_restorable() -> None:
    workspace_source = (ROOT / "apps" / "web" / "components" / "chat-workspace.tsx").read_text(encoding="utf-8")
    client_source = (ROOT / "apps" / "web" / "lib" / "rag-client.ts").read_text(encoding="utf-8")

    assert "SafeCitation" in workspace_source
    assert "citation.citation_id" in workspace_source
    assert "citation.source_format" in workspace_source
    assert "citation.page_number" in workspace_source
    assert "citation.section" in workspace_source
    assert "citation.final_score" in workspace_source
    assert "No supporting sources were found for this answer." in workspace_source
    assert "<details>" in workspace_source
    assert "<summary" in workspace_source
    assert "restoredCitations" in workspace_source
    assert "restoredChatMessage" in workspace_source
    assert "message.metadata" in workspace_source
    assert "storage_path" not in workspace_source
    assert "access_token" not in workspace_source
    assert "refresh_token" not in workspace_source
    assert "citation_id" in client_source
