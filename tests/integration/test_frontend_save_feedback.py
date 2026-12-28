from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def read_frontend(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_successful_saves_refresh_privacy_summary_without_sensitive_data() -> None:
    privacy_client = read_frontend("apps/web/lib/privacy-client.ts")
    privacy_controls = read_frontend("apps/web/components/privacy-controls.tsx")
    onboarding = read_frontend("apps/web/components/learner-onboarding.tsx")
    preferences = read_frontend("apps/web/components/communication-preferences.tsx")
    roadmap = read_frontend("apps/web/components/curriculum-roadmap.tsx")

    assert "PRIVACY_SUMMARY_REFRESH_EVENT" in privacy_client
    assert "requestPrivacySummaryRefresh" in privacy_client
    assert "addEventListener(PRIVACY_SUMMARY_REFRESH_EVENT" in privacy_controls
    assert "removeEventListener(PRIVACY_SUMMARY_REFRESH_EVENT" in privacy_controls
    assert "requestPrivacySummaryRefresh();" in onboarding
    assert preferences.count("requestPrivacySummaryRefresh();") == 2
    assert roadmap.count("requestPrivacySummaryRefresh();") >= 5
    for source in (privacy_client, privacy_controls, onboarding, preferences, roadmap):
        for forbidden in ("access_token", "refresh_token", "owner_id", "storage_path", "password"):
            assert forbidden not in source


def test_save_controls_have_busy_feedback_and_duplicate_guards() -> None:
    onboarding = read_frontend("apps/web/components/learner-onboarding.tsx")
    preferences = read_frontend("apps/web/components/communication-preferences.tsx")
    roadmap = read_frontend("apps/web/components/curriculum-roadmap.tsx")

    assert 'aria-busy={state === "saving"}' in onboarding
    assert 'state === "saving" ? "Saving' in onboarding
    assert 'aria-busy={state === "saving"}' in preferences
    assert 'state === "saving" ? "Saving' in preferences
    assert 'disabled={state === "saving"}' in preferences
    assert 'progressState === "saving"' in roadmap
    assert 'savedAction !== resource.canonical_url' in roadmap
    assert 'savedAction !== saved.id' in roadmap
    assert 'role="status"' in onboarding
    assert 'role="status"' in preferences
    assert 'role="status"' in roadmap


def test_privacy_refresh_is_client_only_and_does_not_mutate_data() -> None:
    privacy_client = read_frontend("apps/web/lib/privacy-client.ts")
    privacy_controls = read_frontend("apps/web/components/privacy-controls.tsx")

    assert 'typeof window !== "undefined"' in privacy_client
    assert 'window.dispatchEvent(new Event(PRIVACY_SUMMARY_REFRESH_EVENT))' in privacy_client
    assert 'apiRequest<PrivacySummary>("/api/v1/privacy/summary", { cache: "no-store" })' in privacy_client
    assert 'getPrivacySummary()' in privacy_controls
    assert 'deleteAllPrivacyData()' in privacy_controls
    assert 'requestPrivacySummaryRefresh' not in privacy_controls
