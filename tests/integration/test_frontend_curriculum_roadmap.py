from pathlib import Path


ROOT = Path(__file__).parents[2]


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_curriculum_roadmap_is_mounted_with_accessible_controls() -> None:
    page = read("apps/web/app/page.tsx")
    component = read("apps/web/components/curriculum-roadmap.tsx")
    data = read("apps/web/lib/curriculum-roadmap.ts")

    assert 'import { CurriculumRoadmap } from "../components/curriculum-roadmap";' in page
    assert "<CurriculumRoadmap />" in page
    assert 'aria-label="Curriculum stages"' in component
    assert "aria-expanded={open}" in component
    assert "aria-pressed={active}" in component
    assert "Curriculum only" in component
    assert "progress tracker" in component
    assert "roadmap.sh" in component and "no roadmap content is copied" in data
    assert "Learning resources" in component
    assert "isApprovedRoadmapResource" in component
    assert "safeRoadmapEmbedUrl" in component
    assert 'loading="lazy"' in component
    assert 'referrerPolicy="no-referrer"' in component
    assert "Open official source" in component
    assert "No approved resources are attached" in component
    assert "embed_allowed" in data
    assert "APPROVED_EMBED_HOSTS" in data
    assert "Find learning resources" in component
    assert "searchLearningResources" in component
    assert 'resourceSearchState === "loading"' in component
    assert "Retry resource search" in component
    assert "Learning resource source" in component
    assert "All configured sources" in component
    assert "Unavailable sources are disabled" in component
    assert "Save resource" in component
    assert "Saved resources" in component
    assert "Private to your account" in component
    assert "Search saved resources" in component
    assert "Clear filters" in component
    assert "Edit private details" in component
    assert "With private note" in component
    assert "normalizeLibraryText" in component
    assert "Filter saved resources by provider" in component
    assert "Filter saved resources by format" in component
    assert "Filter saved resources by roadmap topic" in component
    assert "Filter saved resources by saved status" in component
    assert "listSavedResources" in read("apps/web/lib/saved-resource-client.ts")
    assert "/api/v1/resources/saved" in read("apps/web/lib/saved-resource-client.ts")
    assert "searchLearningResources" in read("apps/web/lib/resource-search-client.ts")


def test_roadmap_state_has_loading_empty_error_and_safe_source_behavior() -> None:
    component = read("apps/web/components/curriculum-roadmap.tsx")
    assert 'state === "loading"' in component
    assert 'state === "empty"' in component
    assert 'state === "error"' in component
    assert 'target="_blank"' in component
    for forbidden in ("owner_id", "access_token", "storage_path", "prompt", "document_content"):
        assert forbidden not in component
        assert forbidden not in read("apps/web/lib/curriculum-roadmap.ts")
        assert forbidden not in read("apps/web/lib/resource-search-client.ts")


def test_resource_search_is_user_initiated_not_mount_triggered() -> None:
    component = read("apps/web/components/curriculum-roadmap.tsx")
    assert "onClick={findLearningResources}" in component
    assert "useEffect(() => {\n    searchLearningResources" not in component
