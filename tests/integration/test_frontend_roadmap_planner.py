from pathlib import Path


ROOT = Path(__file__).parents[2]


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_personalized_roadmap_has_explicit_safe_generation_boundary() -> None:
    component = read("apps/web/components/curriculum-roadmap.tsx")
    client = read("apps/web/lib/roadmap-planner-client.ts")
    assert "Personalize roadmap" in component
    assert "Personalized roadmap" in component
    assert "Your current roadmap was kept" in component
    assert "/api/v1/roadmaps/personalized" in client
    assert "owner_id" not in component and "owner_id" not in client
    assert "access_token" not in component and "access_token" not in client
    assert "prompt" not in component and "document_content" not in client
