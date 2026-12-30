from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_premium_workspace_shell_preserves_product_surfaces_and_safe_ui_boundaries() -> None:
    page = (ROOT / "apps" / "web" / "app" / "page.tsx").read_text(encoding="utf-8")
    studio = (ROOT / "apps" / "web" / "components" / "unified-studio.tsx").read_text(encoding="utf-8")
    styles = (ROOT / "apps" / "web" / "app" / "globals.css").read_text(encoding="utf-8")
    chat = (ROOT / "apps" / "web" / "components" / "chat-workspace.tsx").read_text(encoding="utf-8")
    documents = (ROOT / "apps" / "web" / "components" / "document-workspace.tsx").read_text(encoding="utf-8")

    assert "PROFINO" in page
    assert "Permanent session active" in page
    assert "Anonymous session active" in page
    assert 'aria-label="ProfIno research workspace"' in page
    assert "<UnifiedStudio" in page
    assert "<ChatWorkspace" in studio
    assert "<DocumentWorkspace" in page
    assert "workspace-frame" in page or "workspace-frame" in studio
    assert 'aria-label="Primary navigation"' in page
    assert 'aria-label="Workspace navigation"' in page
    assert 'aria-label="Toggle workspace navigation"' in page
    assert 'aria-expanded={mobileNavOpen}' in page
    assert 'aria-current={activeArea === item.id ? "page" : undefined}' in page
    assert "Knowledge Space" in studio and "Settings" in page
    assert 'aria-disabled="true"' in page
    assert "research-workspace" in chat
    assert "conversation-history" in chat
    assert "knowledge-library" in documents
    assert "onSessionStatusChange" in chat
    assert "@media (prefers-reduced-motion: reduce)" in styles
    assert "focus-visible" in styles
    assert "aria-label=\"ProfIno chat workspace\"" in chat
    assert "aria-label=\"Conversation history\"" in chat
    assert "aria-label=\"Document workspace\"" in documents
    assert "document-library-search" in documents
    assert "storage_path" not in page + chat + documents
    assert "access_token" not in page + chat + documents
    assert "owner_id" not in page + chat + documents
