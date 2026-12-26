from pathlib import Path


ROOT = Path(__file__).parents[2]


def read_frontend(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_onboarding_is_mounted_with_accessible_profile_controls() -> None:
    page = read_frontend("apps/web/app/page.tsx")
    component = read_frontend("apps/web/components/learner-onboarding.tsx")
    client = read_frontend("apps/web/lib/profile-client.ts")

    assert 'import { LearnerOnboarding } from "../components/learner-onboarding";' in page
    assert "<LearnerOnboarding />" in page
    assert 'aria-labelledby="learner-profile-title"' in component
    assert 'aria-busy={state === "saving"}' in component
    assert 'role="status"' in component
    assert 'getLearnerProfile' in client and 'createLearnerProfile' in client and 'updateLearnerProfile' in client
    assert 'isProfileMissing' in client and 'status === 404' in client
    assert '"/api/v1/profile"' in client
    for forbidden in ("access_token", "refresh_token", "owner_id", "storage_path", "api_key"):
        assert forbidden not in component
        assert forbidden not in client


def test_onboarding_keeps_optional_fields_and_safe_error_copy() -> None:
    component = read_frontend("apps/web/components/learner-onboarding.tsx")
    assert "optional" in component
    assert "could not be loaded" in component
    assert "could not be saved" in component
    assert "document" not in component.lower() or "document.getElementById" not in component
