from pathlib import Path


ROOT = Path(__file__).parents[2]


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_roadmap_progress_controls_are_accessible_and_separate() -> None:
    component = read("apps/web/components/curriculum-roadmap.tsx")
    client = read("apps/web/lib/roadmap-progress-client.ts")
    assert "Private progress" in component
    assert "Mark studying" in component
    assert "Mark completed" in component
    assert "Needs review" in component
    assert "Reset progress" in component
    assert "aria-busy" not in component or "aria-live" in component
    assert "/api/v1/roadmaps/" in client
    assert "owner_id" not in component and "owner_id" not in client
    assert "access_token" not in component and "access_token" not in client
