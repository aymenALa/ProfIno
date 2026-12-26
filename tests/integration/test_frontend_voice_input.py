from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_voice_adapter_is_provider_neutral_and_privacy_safe() -> None:
    adapter = (ROOT / "apps" / "web" / "lib" / "voice-input.ts").read_text(encoding="utf-8")
    chat = (ROOT / "apps" / "web" / "components" / "chat-workspace.tsx").read_text(encoding="utf-8")

    for state in ("unavailable", "idle", "requesting-permission", "listening", "transcribing", "ready", "error"):
        assert state in adapter
    assert "VoiceInputAdapter" in adapter
    assert "SpeechRecognition" in adapter
    assert "webkitSpeechRecognition" in adapter
    assert "permission-denied" in adapter
    assert "no-speech" in adapter
    assert "timeout" in adapter
    assert "abort" in adapter
    assert "FormData" not in adapter
    assert "localStorage" not in adapter
    assert "sessionStorage" not in adapter
    assert "fetch(" not in adapter
    assert "audio" not in adapter.lower()
    assert "createBrowserVoiceInputAdapter" in chat
    assert "onTranscript" in chat
    assert "send(query, true)" in chat
    assert "Cancel voice input" in chat
    assert "Review the transcript" in chat
    assert "runtime: runtimeName" in chat
    assert "onTranscript: (transcript) => setQuery(transcript.slice(0, 4000))" in chat
    assert 'updateAssistantStatus("sending")' in chat
    assert 'updateAssistantStatus(response.answer.citations.length > 0 ? "focusing" : "answering")' in chat
    assert 'updateAssistantStatus("answering")' in chat
    assert 'updateAssistantStatus("error")' in chat
    assert "access_token" not in adapter + chat
    assert "owner_id" not in adapter + chat
    assert "authorization" not in adapter + chat


def test_voice_controls_preserve_existing_composer_and_graph_focus_path() -> None:
    chat = (ROOT / "apps" / "web" / "components" / "chat-workspace.tsx").read_text(encoding="utf-8")

    assert 'id="profino-question"' in chat
    assert "event.key === \"Enter\"" in chat
    assert "event.shiftKey" in chat
    assert "onGraphFocusChange?.(firstGraphFocusTarget(response.answer.citations, documents))" in chat
    assert "disabled={sending || !query.trim() || session.status !== \"active\"}" in chat
    assert "aria-live=\"polite\"" in chat


def test_voice_transcripts_require_explicit_send_and_duplicate_submit_is_guarded() -> None:
    chat = (ROOT / "apps" / "web" / "components" / "chat-workspace.tsx").read_text(encoding="utf-8")

    assert "onTranscript: (transcript) => setQuery(transcript.slice(0, 4000))" in chat
    assert "await send(query, true)" in chat
    assert 'if (!normalized || sending || session.status !== "active") return;' in chat
    assert "audio" not in chat.lower()


def test_voice_output_is_explicit_and_lifecycle_safe() -> None:
    output = (ROOT / "apps" / "web" / "lib" / "voice-output.ts").read_text(encoding="utf-8")
    chat = (ROOT / "apps" / "web" / "components" / "chat-workspace.tsx").read_text(encoding="utf-8")

    for state in ("unavailable", "idle", "preparing", "speaking", "paused", "stopped", "error"):
        assert f'"{state}"' in output
    assert "SpeechSynthesisUtterance" in output
    assert "normalizeSpokenText" in output
    assert "MAX_SPOKEN_CHARS" in output
    assert "synthesis.cancel()" in output
    assert "Speak answer" in chat
    assert "Pause answer speech" in chat
    assert "Resume answer speech" in chat
    assert "Stop answer speech" in chat
    assert "onSpeak={message.role === \"assistant\" ? () => speakAnswer(message) : undefined}" in chat
    assert "voiceOutputAdapter.speak(message.content" in chat
    assert "voiceOutputAdapter.stop()" in chat
    assert "automatic" not in output.lower()
    assert "localStorage" not in output
    assert "sessionStorage" not in output
    assert "fetch(" not in output
    assert "access_token" not in output + chat
    assert "owner_id" not in output + chat


def test_voice_preferences_are_bounded_local_only_and_accessible() -> None:
    preferences = (ROOT / "apps" / "web" / "lib" / "voice-preferences.ts").read_text(encoding="utf-8")
    output = (ROOT / "apps" / "web" / "lib" / "voice-output.ts").read_text(encoding="utf-8")
    chat = (ROOT / "apps" / "web" / "components" / "chat-workspace.tsx").read_text(encoding="utf-8")

    assert "DEFAULT_VOICE_PREFERENCES" in preferences
    assert "VOICE_PREFERENCES_KEY" in preferences
    assert "normalizeVoicePreferences" in preferences
    assert "0.5, 2" in preferences
    assert "0, 2" in preferences
    assert "0, 1" in preferences
    assert "localStorage" in preferences
    assert "answer" not in preferences
    assert "citation" not in preferences
    assert "document" not in preferences
    assert "token" not in preferences
    assert "getVoices" in output
    assert "voiceschanged" in chat
    assert "Voice playback settings" in chat
    assert "Enable optional speech playback" in chat
    assert "Browser default" in chat
    assert 'aria-label="Speech rate"' in chat
    assert 'aria-label="Speech pitch"' in chat
    assert 'aria-label="Speech volume"' in chat
    assert "Speech starts only when you choose Speak answer." in chat
    assert "voicePreferences" in chat
    assert "voiceName" in output
    assert "utterance.rate" in output
    assert "utterance.pitch" in output
    assert "utterance.volume" in output
    assert "authorization" not in preferences + output + chat
    assert "owner_id" not in preferences + output + chat
