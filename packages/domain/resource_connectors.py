from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from typing import Literal, Protocol
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .resource_curator import APPROVED_RESOURCE_SOURCES, ResourceCuratorError


ConnectorState = Literal["disabled", "configured", "unavailable", "rate_limited", "verified", "failed"]
ConnectorFailureCategory = Literal[
    "disabled",
    "invalid_input",
    "unapproved_source",
    "invalid_url",
    "free_access_unverified",
    "malformed_response",
    "response_too_large",
    "result_limit_exceeded",
    "rate_limited",
    "invalid_credentials",
    "quota_exceeded",
    "timeout",
    "network_failure",
    "provider_unavailable",
    "unavailable",
]
ResourceType = Literal["course", "documentation", "lecture", "tutorial", "video", "exercise", "book", "other"]
EmbedEligibility = Literal["allowed", "not_allowed", "unknown"]

MAX_CONNECTOR_RESPONSE_BYTES = 512_000
MAX_CONNECTOR_DESCRIPTION_LENGTH = 500
MAX_CONNECTOR_RESULTS = 20
MAX_SEARCH_TERMS = 8
TRACKING_QUERY_KEYS = {"affiliate", "campaign", "coupon", "ref", "redirect", "url", "next", "target"}


class ResourceConnectorError(ValueError):
    def __init__(self, category: ConnectorFailureCategory) -> None:
        self.category = category
        super().__init__()


def _clean_text(value: str, maximum: int) -> str:
    normalized = unicodedata.normalize("NFKC", value)
    normalized = "".join(char if not unicodedata.category(char).startswith("C") else " " for char in normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    if not normalized:
        raise ResourceConnectorError("malformed_response")
    return normalized[:maximum]


def _canonical_connector_url(value: str) -> str:
    if len(value) > 2_048:
        raise ResourceConnectorError("invalid_url")
    parsed = urlsplit(value.strip())
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ResourceConnectorError("invalid_url")
    query = parse_qsl(parsed.query, keep_blank_values=True)
    if any(key.casefold().startswith("utm_") or key.casefold() in TRACKING_QUERY_KEYS for key, _ in query):
        query = [(key, value) for key, value in query if not key.casefold().startswith("utm_") and key.casefold() not in TRACKING_QUERY_KEYS]
    path = parsed.path or "/"
    return urlunsplit(("https", parsed.hostname.casefold().rstrip("."), path.rstrip("/") or "/", urlencode(query), ""))


def _assert_approved_source(provider: str, source_category: str, url: str) -> None:
    parsed = urlsplit(url)
    host = (parsed.hostname or "").casefold().removeprefix("www.")
    for source in APPROVED_RESOURCE_SOURCES:
        source_host = source.host.casefold().removeprefix("www.")
        if source.category != source_category or source.provider.casefold() != provider.casefold():
            continue
        if (host == source_host or host.endswith("." + source_host)) and (not source.path_prefix or parsed.path.casefold().startswith(source.path_prefix.casefold())):
            return
    raise ResourceConnectorError("unapproved_source")


class ResourceConnectorRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: str | None = Field(default=None, max_length=128)
    learner_level: str | None = Field(default=None, max_length=64)
    language: str = Field(default="en", min_length=2, max_length=32)
    free_only: bool = True
    search_terms: list[str] = Field(default_factory=list, max_length=MAX_SEARCH_TERMS)
    source_identifier: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    max_results: int = Field(default=5, ge=1, le=MAX_CONNECTOR_RESULTS)

    @field_validator("subject", "learner_level", "language", mode="before")
    @classmethod
    def normalize_optional_text(cls, value: object) -> object:
        return _clean_text(str(value), 128) if value is not None else value

    @field_validator("search_terms", mode="before")
    @classmethod
    def normalize_terms(cls, value: object) -> object:
        if not isinstance(value, list):
            raise ValueError("search_terms must be a list")
        return [_clean_text(str(term), 64) for term in value]


class FreeAccessEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement: str = Field(min_length=1, max_length=240)
    verified_at: datetime

    @field_validator("statement")
    @classmethod
    def normalize_statement(cls, value: str) -> str:
        return _clean_text(value, 240)


class ResourceConnectorRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=240)
    provider: str = Field(min_length=1, max_length=96)
    canonical_url: str = Field(min_length=1, max_length=2_048)
    resource_type: ResourceType
    instructor_or_author: str | None = Field(default=None, max_length=160)
    description: str = Field(min_length=1, max_length=MAX_CONNECTOR_DESCRIPTION_LENGTH)
    free_access_evidence: FreeAccessEvidence | None = None
    verification_status: Literal["verified", "partially_verified", "unavailable"]
    embed_eligibility: EmbedEligibility = "unknown"
    source_attribution: str = Field(min_length=1, max_length=160)
    accessed_at: datetime
    source_identifier: str = Field(min_length=1, max_length=64)
    video_id: str | None = Field(default=None, max_length=32)
    thumbnail_url: str | None = Field(default=None, max_length=2_048)
    published_at: datetime | None = None
    embed_url: str | None = Field(default=None, max_length=2_048)

    @field_validator("title", "provider", "instructor_or_author", "description", "source_attribution", "source_identifier", mode="before")
    @classmethod
    def normalize_fields(cls, value: object) -> object:
        return _clean_text(str(value), MAX_CONNECTOR_DESCRIPTION_LENGTH) if value is not None else value

    @field_validator("canonical_url", "thumbnail_url", "embed_url", mode="before")
    @classmethod
    def normalize_url(cls, value: object) -> str | None:
        if value is None:
            return None
        try:
            return _canonical_connector_url(str(value))
        except ResourceConnectorError:
            raise ValueError("canonical HTTPS URL required") from None

    @field_validator("accessed_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("accessed_at must include a timezone")
        return value.astimezone(timezone.utc)


class ResourceConnectorResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: ConnectorState
    resources: list[ResourceConnectorRecord] = Field(default_factory=list, max_length=MAX_CONNECTOR_RESULTS)
    failure_category: ConnectorFailureCategory | None = None


class ResourceSourceConnector(Protocol):
    @property
    def state(self) -> ConnectorState: ...

    def search(self, request: ResourceConnectorRequest) -> ResourceConnectorResponse: ...


def _record(
    payload: Mapping[str, object],
    *,
    source_identifier: str,
    provider: str,
    source_category: str,
    resource_type: ResourceType,
    url_key: str = "url",
) -> ResourceConnectorRecord:
    try:
        url = _canonical_connector_url(str(payload[url_key]))
        _assert_approved_source(provider, source_category, url)
        evidence_value = payload.get("free_access_evidence")
        evidence = FreeAccessEvidence.model_validate(evidence_value) if isinstance(evidence_value, Mapping) else None
        if evidence is None:
            raise ResourceConnectorError("free_access_unverified")
        embed = payload.get("embed_eligibility", "unknown")
        if embed == "allowed" and not (resource_type == "video" and urlsplit(url).hostname in {"youtube.com", "www.youtube.com", "youtube-nocookie.com", "www.youtube-nocookie.com"}):
            embed = "not_allowed"
        return ResourceConnectorRecord(
            title=payload["title"], provider=provider, canonical_url=url, resource_type=resource_type,
            instructor_or_author=payload.get("instructor_or_author"), description=payload["description"],
            free_access_evidence=evidence, verification_status=payload.get("verification_status", "verified"),
            embed_eligibility=embed, source_attribution=provider, accessed_at=payload.get("accessed_at", datetime.now(timezone.utc)),
            source_identifier=source_identifier,
        )
    except ResourceConnectorError:
        raise
    except (KeyError, TypeError, ValueError):
        raise ResourceConnectorError("malformed_response") from None


def normalize_youtube_fixture(payload: Mapping[str, object]) -> ResourceConnectorRecord:
    return _record(payload, source_identifier="youtube", provider="freeCodeCamp YouTube", source_category="approved_youtube", resource_type="video")


def normalize_documentation_fixture(payload: Mapping[str, object]) -> ResourceConnectorRecord:
    return _record(payload, source_identifier="official_documentation", provider=str(payload.get("provider", "Python Documentation")), source_category="official_documentation", resource_type="documentation")


def normalize_course_platform_fixture(payload: Mapping[str, object]) -> ResourceConnectorRecord:
    return _record(payload, source_identifier="course_platform", provider=str(payload["provider"]), source_category="recognized_education_platform", resource_type="course")


def normalize_university_course_fixture(payload: Mapping[str, object]) -> ResourceConnectorRecord:
    return _record(payload, source_identifier="university_open_course", provider="MIT OpenCourseWare", source_category="university", resource_type="course")


class FixtureResourceSourceConnector:
    """Disabled-by-default, deterministic connector with no HTTP transport."""

    def __init__(self, records: Iterable[ResourceConnectorRecord] = (), *, enabled: bool = False) -> None:
        self._records = tuple(records)
        self._enabled = enabled

    @property
    def state(self) -> ConnectorState:
        return "configured" if self._enabled else "disabled"

    def search(self, request: ResourceConnectorRequest) -> ResourceConnectorResponse:
        if not self._enabled:
            return ResourceConnectorResponse(state="disabled", resources=[], failure_category="disabled")
        selected: list[ResourceConnectorRecord] = []
        seen: set[str] = set()
        for record in self._records:
            if record.source_identifier != request.source_identifier or record.canonical_url in seen:
                continue
            if request.free_only and record.free_access_evidence is None:
                continue
            if request.language and request.language.casefold() != "en":
                continue
            seen.add(record.canonical_url)
            selected.append(record)
        selected = selected[: request.max_results]
        return ResourceConnectorResponse(state="verified" if selected else "unavailable", resources=selected, failure_category=None if selected else "unavailable")
