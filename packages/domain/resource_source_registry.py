from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .resource_connectors import (
    ConnectorFailureCategory,
    ConnectorState,
    ResourceConnectorRequest,
    ResourceConnectorResponse,
    ResourceConnectorRecord,
    ResourceSourceConnector,
)


ResourceSourceId = Literal["youtube", "official_documentation", "university_open_course", "learning_platform"]
SourceCategory = Literal["approved_youtube", "official_documentation", "university", "recognized_education_platform"]
CapabilityReason = Literal["not_configured", "not_implemented", "temporarily_unavailable", "invalid_configuration"]


class ResourceSourceCapability(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_name: ResourceSourceId
    display_label: str = Field(min_length=1, max_length=80)
    source_category: SourceCategory
    configured: bool
    enabled: bool
    available: bool
    requires_api_key: bool
    reason: CapabilityReason | None = None


class ResourceSourceSearchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resources: list[ResourceConnectorRecord] = Field(default_factory=list, max_length=20)
    state: ConnectorState
    failure_category: ConnectorFailureCategory | None = None


_DEFINITIONS: tuple[tuple[ResourceSourceId, str, SourceCategory, bool], ...] = (
    ("youtube", "YouTube", "approved_youtube", True),
    ("official_documentation", "Official documentation", "official_documentation", False),
    ("university_open_course", "University open courses", "university", False),
    ("learning_platform", "Approved learning platforms", "recognized_education_platform", False),
)


def _normalized_title(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold()
    return re.sub(r"[^\w]+", " ", value, flags=re.UNICODE).strip()


class ResourceSourceRegistry:
    """Deterministic allowlist for safe, independently configured source connectors."""

    def __init__(self, connectors: Mapping[ResourceSourceId, ResourceSourceConnector]) -> None:
        self._connectors = dict(connectors)

    def capabilities(self) -> list[ResourceSourceCapability]:
        result: list[ResourceSourceCapability] = []
        for source_name, label, category, requires_key in _DEFINITIONS:
            connector = self._connectors[source_name]
            state = connector.state
            configured = state != "disabled"
            available = state in {"configured", "verified"}
            result.append(ResourceSourceCapability(
                source_name=source_name,
                display_label=label,
                source_category=category,
                configured=configured,
                enabled=available,
                available=available,
                requires_api_key=requires_key,
                reason=None if available else ("not_configured" if requires_key else "not_implemented"),
            ))
        return result

    def connector(self, source_name: ResourceSourceId) -> ResourceSourceConnector:
        return self._connectors[source_name]

    def search(self, request: ResourceConnectorRequest, source_name: ResourceSourceId | None = None) -> ResourceSourceSearchResult:
        capabilities = {item.source_name: item for item in self.capabilities()}
        selected = [source_name] if source_name else [item.source_name for item in self.capabilities() if item.available]
        if not selected:
            return ResourceSourceSearchResult(state="disabled", resources=[], failure_category="disabled")
        if source_name is not None and not capabilities[source_name].available:
            return ResourceSourceSearchResult(state="disabled", resources=[], failure_category="disabled")

        resources: list[ResourceConnectorRecord] = []
        failures: list[ConnectorFailureCategory] = []
        seen_urls: set[str] = set()
        seen_titles: set[str] = set()
        for selected_source in selected[:4]:
            response = self._connectors[selected_source].search(request.model_copy(update={"source_identifier": selected_source}))
            if response.failure_category:
                failures.append(response.failure_category)
            for record in response.resources:
                title_key = _normalized_title(record.title)
                if record.canonical_url in seen_urls or (title_key and title_key in seen_titles):
                    continue
                seen_urls.add(record.canonical_url)
                seen_titles.add(title_key)
                resources.append(record)
                if len(resources) >= request.max_results:
                    break
            if len(resources) >= request.max_results:
                break
        if resources:
            return ResourceSourceSearchResult(state="verified", resources=resources[:request.max_results])
        if failures:
            first = failures[0]
            return ResourceSourceSearchResult(state="failed", resources=[], failure_category=first)
        return ResourceSourceSearchResult(state="unavailable", resources=[], failure_category="unavailable")
