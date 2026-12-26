from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from datetime import datetime, timezone
from typing import Literal, Protocol
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator


ResourceSourceCategory = Literal[
    "university",
    "official_documentation",
    "recognized_education_platform",
    "trusted_nonprofit",
    "approved_youtube",
]
ResourceReliability = Literal["institutional", "recognized_platform", "reviewed_channel"]
FreeAccessStatus = Literal["verified_free", "partially_verified", "unverified", "not_free"]
ResourceFormat = Literal["course", "documentation", "lecture", "tutorial", "video", "book", "exercise", "other"]
CuratorFailureCategory = Literal[
    "disabled",
    "invalid_input",
    "no_approved_resources",
    "free_access_unverified",
    "unapproved_source",
    "invalid_resource",
    "result_limit_exceeded",
]


class ResourceCuratorError(ValueError):
    """Safe contract error; raw external results are never retained."""

    def __init__(self, category: CuratorFailureCategory) -> None:
        self.category = category
        super().__init__()


class ApprovedSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1, max_length=96)
    category: ResourceSourceCategory
    host: str = Field(min_length=1, max_length=253)
    path_prefix: str = Field(default="", max_length=256)
    reliability: ResourceReliability


APPROVED_RESOURCE_SOURCES: tuple[ApprovedSource, ...] = (
    ApprovedSource(provider="Coursera", category="recognized_education_platform", host="coursera.org", reliability="recognized_platform"),
    ApprovedSource(provider="IBM SkillsBuild", category="recognized_education_platform", host="skillsbuild.org", reliability="recognized_platform"),
    ApprovedSource(provider="edX", category="recognized_education_platform", host="edx.org", reliability="recognized_platform"),
    ApprovedSource(provider="Khan Academy", category="trusted_nonprofit", host="khanacademy.org", reliability="institutional"),
    ApprovedSource(provider="freeCodeCamp", category="trusted_nonprofit", host="freecodecamp.org", reliability="institutional"),
    ApprovedSource(provider="MIT OpenCourseWare", category="university", host="ocw.mit.edu", reliability="institutional"),
    ApprovedSource(provider="Python Documentation", category="official_documentation", host="docs.python.org", reliability="institutional"),
    ApprovedSource(provider="MDN Web Docs", category="official_documentation", host="developer.mozilla.org", reliability="institutional"),
    ApprovedSource(provider="Microsoft Learn", category="official_documentation", host="learn.microsoft.com", reliability="institutional"),
    ApprovedSource(provider="freeCodeCamp YouTube", category="approved_youtube", host="youtube.com", path_prefix="/@freecodecamp", reliability="reviewed_channel"),
)


SHORTENED_HOSTS = {"bit.ly", "tinyurl.com", "t.co", "goo.gl", "is.gd", "ow.ly", "buff.ly"}
TRACKING_QUERY_KEYS = {"affiliate", "campaign", "coupon", "ref", "redirect", "url", "next", "target"}
MAX_URL_LENGTH = 2_048


def _normalized_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value)
    normalized = "".join(char if not unicodedata.category(char).startswith("C") else " " for char in normalized)
    normalized = "".join(" " if unicodedata.category(char).startswith("P") else char for char in normalized)
    return re.sub(r"\s+", " ", normalized).strip().casefold()


def _canonical_url(value: str) -> str:
    if len(value) > MAX_URL_LENGTH:
        raise ResourceCuratorError("invalid_resource")
    parsed = urlsplit(value.strip())
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ResourceCuratorError("invalid_resource")
    host = parsed.hostname.casefold().rstrip(".")
    if host in SHORTENED_HOSTS:
        raise ResourceCuratorError("invalid_resource")
    query = parse_qsl(parsed.query, keep_blank_values=True)
    if any(key.casefold().startswith("utm_") or key.casefold() in TRACKING_QUERY_KEYS for key, _ in query):
        raise ResourceCuratorError("invalid_resource")
    path = parsed.path or "/"
    if path != "/":
        path = path.rstrip("/")
    return urlunsplit(("https", host, path, urlencode(query), ""))


class ResourceCuratorRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    learner_goal: str = Field(min_length=1, max_length=2_000)
    subject: str | None = Field(default=None, max_length=128)
    level: str | None = Field(default=None, max_length=64)
    language: str = Field(default="en", min_length=2, max_length=32)
    max_results: int = Field(default=5, ge=1, le=20)
    free_only: bool = True

    @field_validator("learner_goal")
    @classmethod
    def validate_goal(cls, value: str) -> str:
        if not _normalized_text(value):
            raise ValueError("learner_goal must contain text")
        return value.strip()


class ResourceCandidate(BaseModel):
    """Controlled catalog input; never a raw provider or web response."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=240)
    provider: str = Field(min_length=1, max_length=96)
    canonical_url: str = Field(min_length=1, max_length=2_048)
    subject: str = Field(min_length=1, max_length=128)
    level: str = Field(min_length=1, max_length=64)
    language: str = Field(min_length=2, max_length=32)
    format: ResourceFormat
    free_access_status: FreeAccessStatus
    source_category: ResourceSourceCategory
    short_description: str = Field(min_length=1, max_length=500)
    verification_timestamp: datetime
    learning_order: int | None = Field(default=None, ge=0, le=1_000)


class ResourceRecommendation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=240)
    provider: str = Field(min_length=1, max_length=96)
    canonical_url: str = Field(min_length=1, max_length=2_048)
    subject: str = Field(min_length=1, max_length=128)
    level: str = Field(min_length=1, max_length=64)
    language: str = Field(min_length=2, max_length=32)
    format: ResourceFormat
    free_access_status: FreeAccessStatus
    source_reliability: ResourceReliability
    short_description: str = Field(min_length=1, max_length=500)
    verification_timestamp: datetime
    learning_order: int | None = Field(default=None, ge=0, le=1_000)
    recommendation_reason: str = Field(min_length=1, max_length=240)


class ResourceCuratorResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resources: list[ResourceRecommendation] = Field(max_length=20)
    verification_status: Literal["verified", "partially_verified", "unavailable"]
    failure_category: CuratorFailureCategory | None = None


class ResourceCuratorAgent(Protocol):
    def curate(self, request: ResourceCuratorRequest) -> ResourceCuratorResponse: ...


def _find_approved_source(candidate: ResourceCandidate, registry: Iterable[ApprovedSource]) -> ApprovedSource:
    parsed = urlsplit(_canonical_url(candidate.canonical_url))
    host = (parsed.hostname or "").casefold().removeprefix("www.")
    for source in registry:
        source_host = source.host.casefold().removeprefix("www.")
        host_matches = host == source_host or host.endswith("." + source_host)
        path_matches = not source.path_prefix or parsed.path.casefold().startswith(source.path_prefix.casefold())
        provider_matches = _normalized_text(source.provider) == _normalized_text(candidate.provider)
        if host_matches and path_matches and provider_matches and source.category == candidate.source_category:
            return source
    raise ResourceCuratorError("unapproved_source")


def normalize_resource(candidate: ResourceCandidate, registry: Iterable[ApprovedSource] = APPROVED_RESOURCE_SOURCES) -> ResourceRecommendation:
    source = _find_approved_source(candidate, registry)
    canonical_url = _canonical_url(candidate.canonical_url)
    if candidate.free_access_status == "not_free":
        raise ResourceCuratorError("free_access_unverified")
    return ResourceRecommendation(
        title=" ".join(candidate.title.split()),
        provider=source.provider,
        canonical_url=canonical_url,
        subject=" ".join(candidate.subject.split()),
        level=" ".join(candidate.level.split()),
        language=candidate.language.casefold().strip(),
        format=candidate.format,
        free_access_status=candidate.free_access_status,
        source_reliability=source.reliability,
        short_description=" ".join(candidate.short_description.split()),
        verification_timestamp=candidate.verification_timestamp,
        learning_order=candidate.learning_order,
        recommendation_reason="Approved source with a bounded, verified catalog record.",
    )


class FakeResourceCurator:
    """Deterministic catalog curator; it never searches or contacts the network."""

    def __init__(
        self,
        catalog: Iterable[ResourceCandidate] = (),
        *,
        enabled: bool = False,
        registry: Iterable[ApprovedSource] = APPROVED_RESOURCE_SOURCES,
    ) -> None:
        self._catalog = tuple(catalog)
        self._enabled = enabled
        self._registry = tuple(registry)

    def curate(self, request: ResourceCuratorRequest) -> ResourceCuratorResponse:
        if not self._enabled:
            return ResourceCuratorResponse(resources=[], verification_status="unavailable", failure_category="disabled")
        normalized: list[ResourceRecommendation] = []
        seen_urls: set[str] = set()
        for candidate in self._catalog:
            try:
                resource = normalize_resource(candidate, self._registry)
            except ResourceCuratorError:
                continue
            if request.free_only and resource.free_access_status != "verified_free":
                continue
            if request.language and resource.language != request.language.casefold().strip():
                continue
            if request.level and _normalized_text(resource.level) not in {_normalized_text(request.level), "all", "beginner to advanced"}:
                continue
            if request.subject and not self._matches(request.subject, resource.subject, resource.title, resource.short_description):
                continue
            if resource.canonical_url in seen_urls:
                continue
            seen_urls.add(resource.canonical_url)
            normalized.append(resource)

        goal_terms = set(_normalized_text(request.learner_goal).split())
        reliability_rank = {"institutional": 0, "recognized_platform": 1, "reviewed_channel": 2}
        normalized.sort(
            key=lambda resource: (
                -len(goal_terms.intersection(set(_normalized_text(resource.subject + " " + resource.title).split()))),
                reliability_rank[resource.source_reliability],
                0 if resource.language == request.language.casefold().strip() else 1,
                resource.learning_order if resource.learning_order is not None else 1_000,
                resource.canonical_url,
            )
        )
        selected = normalized[: request.max_results]
        if not selected:
            return ResourceCuratorResponse(
                resources=[],
                verification_status="unavailable",
                failure_category="no_approved_resources",
            )
        status = "verified" if all(resource.free_access_status == "verified_free" for resource in selected) else "partially_verified"
        return ResourceCuratorResponse(resources=selected, verification_status=status)

    @staticmethod
    def _matches(query: str, *fields: str) -> bool:
        terms = set(_normalized_text(query).split())
        haystack = set(_normalized_text(" ".join(fields)).split())
        return bool(terms.intersection(haystack))
