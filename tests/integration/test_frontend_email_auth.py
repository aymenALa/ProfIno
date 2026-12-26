from pathlib import Path


def test_email_auth_ui_uses_forms_and_does_not_persist_credentials():
    root = Path(__file__).resolve().parents[2]
    component = (root / "apps" / "web" / "components" / "email-auth-controls.tsx").read_text(encoding="utf-8")
    client = (root / "apps" / "web" / "lib" / "email-auth-client.ts").read_text(encoding="utf-8")
    assert 'type="password"' in component
    assert "autoComplete" in component
    assert "localStorage" not in component + client
    assert "sessionStorage" not in component + client
    assert "access_token" not in component + client
    assert 'profino:auth-session-changed' in component


def test_email_auth_refreshes_workspace_session_and_distinguishes_permanent_state():
    root = Path(__file__).resolve().parents[2]
    component = (root / "apps" / "web" / "components" / "chat-workspace.tsx").read_text(encoding="utf-8")
    page = (root / "apps" / "web" / "app" / "page.tsx").read_text(encoding="utf-8")
    assert "bootstrapAnonymousSession(force)" in component
    assert "session.session.is_anonymous === false" in component
    assert "Permanent session active" in page
    assert "Anonymous session active" in page


def test_voice_capabilities_are_client_ready_gated_for_ssr_determinism():
    root = Path(__file__).resolve().parents[2]
    chat = (root / "apps" / "web" / "components" / "chat-workspace.tsx").read_text(encoding="utf-8")
    voice_input = (root / "apps" / "web" / "lib" / "voice-input.ts").read_text(encoding="utf-8")
    voice_output = (root / "apps" / "web" / "lib" / "voice-output.ts").read_text(encoding="utf-8")
    assert "browserReady" in chat
    assert "createBrowserVoiceInputAdapter(15000, browserReady)" in chat
    assert "createBrowserVoiceOutputAdapter(browserReady)" in chat
    assert "!browserReady || typeof window === \"undefined\"" in voice_input
    assert "!browserReady || typeof window === \"undefined\"" in voice_output
