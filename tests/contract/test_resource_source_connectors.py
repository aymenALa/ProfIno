from datetime import datetime, timezone

import pytest

from packages.domain.resource_connectors import (
    FixtureResourceSourceConnector,
    ResourceConnectorError,
    ResourceConnectorRequest,
    normalize_documentation_fixture,
    normalize_course_platform_fixture,
    normalize_university_course_fixture,
    normalize_youtube_fixture,
)


NOW = datetime(2026, 12, 25, tzinfo=timezone.utc)


def _documentation_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "provider": "Python Documentation",
        "title": "Python tutorial",
        "url": "https://docs.python.org/3/tutorial/?utm_source=test",
        "description": "A bounded official documentation fixture.",
        "free_access_evidence": {"statement": "Official documentation is available without payment.", "verified_at": NOW},
        "verification_status": "verified",
        "accessed_at": NOW,
    }
    payload.update(overrides)
    return payload


def test_official_fixture_normalizes_tracking_and_requires_evidence() -> None:
    record = normalize_documentation_fixture(_documentation_payload())
    assert record.canonical_url == "https://docs.python.org/3/tutorial"
    assert record.source_identifier == "official_documentation"
    assert record.free_access_evidence is not None

    with pytest.raises(ResourceConnectorError) as error:
        normalize_documentation_fixture(_documentation_payload(free_access_evidence=None))
    assert error.value.category == "free_access_unverified"


def test_disabled_fixture_connector_makes_no_network_request() -> None:
    record = normalize_documentation_fixture(_documentation_payload())
    connector = FixtureResourceSourceConnector([record])
    result = connector.search(ResourceConnectorRequest(source_identifier="official_documentation"))
    assert connector.state == "disabled"
    assert result.state == "disabled"
    assert result.resources == []
    assert result.failure_category == "disabled"


def test_enabled_fixture_connector_is_bounded_and_deduplicated() -> None:
    record = normalize_documentation_fixture(_documentation_payload())
    connector = FixtureResourceSourceConnector([record, record], enabled=True)
    result = connector.search(ResourceConnectorRequest(source_identifier="official_documentation", max_results=1))
    assert result.state == "verified"
    assert len(result.resources) == 1


def test_youtube_fixture_requires_approved_shape_and_no_arbitrary_host() -> None:
    payload = {
        "title": "Official video fixture",
        "url": "https://www.youtube.com/@freecodecamp/example",
        "description": "A bounded approved-channel fixture.",
        "free_access_evidence": {"statement": "The catalog record marks access as free.", "verified_at": NOW},
        "verification_status": "verified",
        "accessed_at": NOW,
    }
    record = normalize_youtube_fixture(payload)
    assert record.provider == "freeCodeCamp YouTube"
    assert record.embed_eligibility == "unknown"

    with pytest.raises(ResourceConnectorError) as error:
        normalize_youtube_fixture({**payload, "url": "https://example.invalid/video"})
    assert error.value.category == "unapproved_source"


def test_course_and_university_fixture_shapes_use_the_same_safe_boundary() -> None:
    common = {
        "title": "Open learning fixture",
        "description": "A bounded official-source fixture.",
        "free_access_evidence": {"statement": "The catalog record marks access as free.", "verified_at": NOW},
        "verification_status": "verified",
        "accessed_at": NOW,
    }
    course = normalize_course_platform_fixture({**common, "provider": "edX", "url": "https://edx.org"})
    university = normalize_university_course_fixture({**common, "url": "https://ocw.mit.edu"})
    assert course.resource_type == "course"
    assert course.source_identifier == "course_platform"
    assert university.provider == "MIT OpenCourseWare"
    assert university.source_identifier == "university_open_course"
