from __future__ import annotations

from datetime import datetime, timezone

from packages.domain.resource_connectors import FixtureResourceSourceConnector, ResourceConnectorRecord, ResourceConnectorRequest
from packages.domain.resource_source_registry import ResourceSourceRegistry


def _record(title: str, url: str) -> ResourceConnectorRecord:
    return ResourceConnectorRecord(
        title=title,
        provider="Approved source",
        canonical_url=url,
        resource_type="course",
        description="Bounded fixture resource.",
        free_access_evidence={"statement": "Verified public access.", "verified_at": datetime.now(timezone.utc)},
        verification_status="verified",
        source_attribution="Approved source",
        accessed_at=datetime.now(timezone.utc),
        source_identifier="official_documentation",
    )


def test_capabilities_are_deterministic_and_safe() -> None:
    registry = ResourceSourceRegistry({
        "youtube": FixtureResourceSourceConnector(enabled=False),
        "official_documentation": FixtureResourceSourceConnector(),
        "university_open_course": FixtureResourceSourceConnector(),
        "learning_platform": FixtureResourceSourceConnector(),
    })
    capabilities = registry.capabilities()
    assert [item.source_name for item in capabilities] == ["youtube", "official_documentation", "university_open_course", "learning_platform"]
    assert all(not item.available for item in capabilities)
    assert all("endpoint" not in item.model_dump_json() and "token" not in item.model_dump_json() for item in capabilities)


def test_fixture_search_deduplicates_by_url_and_normalized_title() -> None:
    records = (_record("Python  Course", "https://docs.python.org/tutorial"), _record("Python Course", "https://docs.python.org/other"))
    fixture = FixtureResourceSourceConnector(records, enabled=True)
    registry = ResourceSourceRegistry({
        "youtube": FixtureResourceSourceConnector(),
        "official_documentation": fixture,
        "university_open_course": FixtureResourceSourceConnector(),
        "learning_platform": FixtureResourceSourceConnector(),
    })
    result = registry.search(ResourceConnectorRequest(source_identifier="official_documentation", search_terms=["Python"], max_results=5), "official_documentation")
    assert result.state == "verified"
    assert len(result.resources) == 1


def test_unimplemented_explicit_source_is_disabled_without_network() -> None:
    registry = ResourceSourceRegistry({
        "youtube": FixtureResourceSourceConnector(),
        "official_documentation": FixtureResourceSourceConnector(),
        "university_open_course": FixtureResourceSourceConnector(),
        "learning_platform": FixtureResourceSourceConnector(),
    })
    result = registry.search(ResourceConnectorRequest(source_identifier="youtube", search_terms=["Python"]), "university_open_course")
    assert result.failure_category == "disabled"
