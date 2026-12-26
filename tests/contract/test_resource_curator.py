from __future__ import annotations

from datetime import datetime, timezone

import pytest

from packages.domain.resource_curator import (
    APPROVED_RESOURCE_SOURCES,
    ApprovedSource,
    FakeResourceCurator,
    ResourceCandidate,
    ResourceCuratorError,
    ResourceCuratorRequest,
    normalize_resource,
)


VERIFIED_AT = datetime(2026, 12, 25, tzinfo=timezone.utc)


def _candidate(
    *,
    title: str = "Python Fundamentals",
    url: str = "https://docs.python.org/3/tutorial/",
    provider: str = "Python Documentation",
    subject: str = "Python programming",
    level: str = "beginner",
    language: str = "en",
    free_access_status: str = "verified_free",
    source_category: str = "official_documentation",
    learning_order: int | None = 1,
) -> ResourceCandidate:
    return ResourceCandidate(
        title=title,
        provider=provider,
        canonical_url=url,
        subject=subject,
        level=level,
        language=language,
        format="documentation",
        free_access_status=free_access_status,
        source_category=source_category,
        short_description="A bounded learning resource.",
        verification_timestamp=VERIFIED_AT,
        learning_order=learning_order,
    )


def test_approved_resource_normalizes_to_safe_metadata() -> None:
    resource = normalize_resource(_candidate())

    assert resource.provider == "Python Documentation"
    assert resource.canonical_url == "https://docs.python.org/3/tutorial"
    assert resource.source_reliability == "institutional"
    assert resource.free_access_status == "verified_free"
    assert resource.recommendation_reason


@pytest.mark.parametrize(
    "url",
    [
        "http://docs.python.org/3/tutorial",
        "https://bit.ly/python-course",
        "https://docs.python.org/3/tutorial?utm_source=ad",
        "https://docs.python.org/3/tutorial?affiliate=partner",
    ],
)
def test_resource_policy_rejects_http_shortened_and_tracking_urls(url: str) -> None:
    with pytest.raises(ResourceCuratorError):
        normalize_resource(_candidate(url=url))


def test_unapproved_sources_and_non_free_resources_are_rejected() -> None:
    unapproved = _candidate(
        provider="Unknown Site",
        url="https://example.com/course",
        source_category="recognized_education_platform",
    )
    with pytest.raises(ResourceCuratorError):
        normalize_resource(unapproved)

    with pytest.raises(ResourceCuratorError):
        normalize_resource(_candidate(free_access_status="not_free"))


def test_registry_supports_explicit_university_entries_without_accepting_arbitrary_domains() -> None:
    registry = (
        ApprovedSource(
            provider="Example University",
            category="university",
            host="courses.example.edu",
            reliability="institutional",
        ),
    )
    resource = normalize_resource(
        _candidate(
            provider="Example University",
            url="https://courses.example.edu/intro",
            source_category="university",
        ),
        registry,
    )
    assert resource.source_reliability == "institutional"


def test_fake_curator_is_disabled_by_default_and_makes_no_network_call() -> None:
    curator = FakeResourceCurator([_candidate()])

    result = curator.curate(ResourceCuratorRequest(learner_goal="learn Python"))

    assert result.resources == []
    assert result.failure_category == "disabled"


def test_fake_curator_filters_free_language_level_subject_and_removes_duplicates() -> None:
    catalog = [
        _candidate(title="Python Basics", learning_order=2),
        _candidate(title="Python Basics duplicate", learning_order=3),
        _candidate(
            title="Python avancé",
            url="https://docs.python.org/fr/tutorial",
            language="fr",
            learning_order=1,
        ),
        _candidate(
            title="Python Library Reference",
            url="https://docs.python.org/3/library/",
            free_access_status="verified_free",
        ),
    ]
    curator = FakeResourceCurator(catalog, enabled=True)

    result = curator.curate(
        ResourceCuratorRequest(
            learner_goal="Learn Python programming",
            subject="Python",
            level="beginner",
            language="en",
            max_results=5,
            free_only=True,
        )
    )

    assert len(result.resources) == 2
    assert result.verification_status == "verified"
    assert [resource.canonical_url for resource in result.resources] == [
        "https://docs.python.org/3/library",
        "https://docs.python.org/3/tutorial",
    ]


def test_fake_curator_is_deterministic_and_bounded() -> None:
    catalog = [_candidate(title=f"Python {index}", url=f"https://docs.python.org/3/tutorial/{index}") for index in range(10)]
    curator = FakeResourceCurator(catalog, enabled=True)
    request = ResourceCuratorRequest(learner_goal="Python", max_results=3)

    first = curator.curate(request)
    second = curator.curate(request)

    assert first == second
    assert len(first.resources) == 3
    assert all(len(resource.title) <= 240 for resource in first.resources)
    assert all(len(resource.short_description) <= 500 for resource in first.resources)


def test_resource_projection_contains_no_sensitive_fields() -> None:
    response = FakeResourceCurator([_candidate()], enabled=True).curate(
        ResourceCuratorRequest(learner_goal="Python")
    )

    serialized = response.model_dump_json()
    for forbidden in ("owner_id", "storage_path", "access_token", "prompt", "document_content", "raw_response"):
        assert forbidden not in serialized


def test_approved_registry_is_stable_and_contains_requested_source_families() -> None:
    providers = {source.provider for source in APPROVED_RESOURCE_SOURCES}

    assert {"Coursera", "IBM SkillsBuild", "edX", "Khan Academy", "freeCodeCamp", "MIT OpenCourseWare"} <= providers
