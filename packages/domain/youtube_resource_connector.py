from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Protocol
from urllib.parse import urlencode

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from .resource_connectors import (
    MAX_CONNECTOR_RESPONSE_BYTES,
    ResourceConnectorError,
    ResourceConnectorRequest,
    ResourceConnectorResponse,
    ResourceConnectorRecord,
    ResourceSourceConnector,
    _canonical_connector_url,
)


YOUTUBE_API_HOST = "www.googleapis.com"
YOUTUBE_SEARCH_PATH = "/youtube/v3/search"
YOUTUBE_VIDEOS_PATH = "/youtube/v3/videos"
VIDEO_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{6,32}$")


class YouTubeConnectorConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    api_key: SecretStr | None = None
    timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    max_results: int = Field(default=5, ge=1, le=20)
    max_response_bytes: int = Field(default=MAX_CONNECTOR_RESPONSE_BYTES, ge=1_024, le=2_000_000)


class YouTubeHTTPResponse(Protocol):
    status_code: int
    content: bytes

    def json(self) -> object: ...


class YouTubeHTTPTransport(Protocol):
    def get(self, url: str, *, params: Mapping[str, str], timeout: float) -> YouTubeHTTPResponse: ...


class HttpxYouTubeTransport:
    """Official-host transport; the connector never follows arbitrary URLs."""

    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client or httpx.Client(timeout=10.0, follow_redirects=False)

    def get(self, url: str, *, params: Mapping[str, str], timeout: float) -> YouTubeHTTPResponse:
        return self._client.get(url, params=params, timeout=timeout)


def _safe_reason(status_code: int, payload: object) -> str:
    if status_code == 403 and isinstance(payload, Mapping):
        error = payload.get("error")
        if isinstance(error, Mapping):
            errors = error.get("errors")
            if isinstance(errors, list) and errors and isinstance(errors[0], Mapping) and errors[0].get("reason") in {"quotaExceeded", "dailyLimitExceeded"}:
                return "quota_exceeded"
    if status_code in {401, 403}:
        return "invalid_credentials"
    if status_code == 429:
        return "rate_limited"
    if 500 <= status_code <= 599:
        return "provider_unavailable"
    return "malformed_response"


class YouTubeResourceSourceConnector(ResourceSourceConnector):
    """Backend-only official YouTube Data API adapter; disabled unless explicitly configured."""

    def __init__(self, config: YouTubeConnectorConfig, transport: YouTubeHTTPTransport | None = None) -> None:
        self._config = config
        self._transport = transport or HttpxYouTubeTransport()

    @property
    def state(self) -> str:
        if not self._config.enabled or self._config.api_key is None:
            return "disabled"
        return "configured"

    def _request_json(self, path: str, params: dict[str, str]) -> tuple[int, object] | ResourceConnectorError:
        if self._config.api_key is None:
            return ResourceConnectorError("disabled")
        try:
            response = self._transport.get(
                f"https://{YOUTUBE_API_HOST}{path}",
                params={**params, "key": self._config.api_key.get_secret_value()},
                timeout=self._config.timeout_seconds,
            )
            if len(response.content) > self._config.max_response_bytes:
                return ResourceConnectorError("response_too_large")
            payload = response.json()
            if response.status_code < 200 or response.status_code >= 300:
                return ResourceConnectorError(_safe_reason(response.status_code, payload))
            return response.status_code, payload
        except (httpx.TimeoutException, TimeoutError):
            return ResourceConnectorError("timeout")
        except httpx.TransportError:
            return ResourceConnectorError("network_failure")
        except (ValueError, TypeError):
            return ResourceConnectorError("malformed_response")
        except Exception:
            return ResourceConnectorError("provider_unavailable")

    def search(self, request: ResourceConnectorRequest) -> ResourceConnectorResponse:
        if request.source_identifier != "youtube":
            return ResourceConnectorResponse(state="failed", resources=[], failure_category="invalid_input")
        if not self._config.enabled or self._config.api_key is None:
            return ResourceConnectorResponse(state="disabled", resources=[], failure_category="disabled")
        query = " ".join(term for term in [*request.search_terms, request.subject or "", request.learner_level or ""] if term).strip()[:240]
        if not query:
            return ResourceConnectorResponse(state="failed", resources=[], failure_category="invalid_input")
        search_result = self._request_json(YOUTUBE_SEARCH_PATH, {
            "part": "snippet", "type": "video", "safeSearch": "strict", "maxResults": str(min(request.max_results, self._config.max_results)), "q": query,
        })
        if isinstance(search_result, ResourceConnectorError):
            return ResourceConnectorResponse(state="failed", resources=[], failure_category=search_result.category)
        _, search_payload = search_result
        if not isinstance(search_payload, Mapping) or not isinstance(search_payload.get("items"), list):
            return ResourceConnectorResponse(state="failed", resources=[], failure_category="malformed_response")
        items = search_payload["items"][: self._config.max_results]
        ids: list[str] = []
        snippets: dict[str, Mapping[str, object]] = {}
        for item in items:
            if not isinstance(item, Mapping) or not isinstance(item.get("id"), Mapping) or not isinstance(item["id"].get("videoId"), str) or not isinstance(item.get("snippet"), Mapping):
                continue
            video_id = item["id"]["videoId"]
            if VIDEO_ID_PATTERN.fullmatch(video_id) and video_id not in snippets:
                ids.append(video_id)
                snippets[video_id] = item["snippet"]
        if not ids:
            return ResourceConnectorResponse(state="unavailable", resources=[], failure_category="unavailable")
        detail_result = self._request_json(YOUTUBE_VIDEOS_PATH, {"part": "snippet,status", "id": ",".join(ids)})
        if isinstance(detail_result, ResourceConnectorError):
            return ResourceConnectorResponse(state="failed", resources=[], failure_category=detail_result.category)
        _, detail_payload = detail_result
        if not isinstance(detail_payload, Mapping) or not isinstance(detail_payload.get("items"), list):
            return ResourceConnectorResponse(state="failed", resources=[], failure_category="malformed_response")
        resources: list[ResourceConnectorRecord] = []
        for item in detail_payload["items"][: self._config.max_results]:
            if not isinstance(item, Mapping) or not isinstance(item.get("id"), str) or item["id"] not in snippets or not isinstance(item.get("status"), Mapping):
                continue
            status = item["status"]
            if status.get("privacyStatus") != "public":
                continue
            embeddable = status.get("embeddable") is True
            snippet = snippets[item["id"]]
            try:
                video_id = item["id"]
                canonical_url = _canonical_connector_url(f"https://www.youtube.com/watch?{urlencode({'v': video_id})}")
                published_at = datetime.fromisoformat(str(snippet["publishedAt"]).replace("Z", "+00:00"))
                thumbnail = snippet.get("thumbnails")
                thumbnail_url = thumbnail.get("default", {}).get("url") if isinstance(thumbnail, Mapping) and isinstance(thumbnail.get("default"), Mapping) else None
                resource = ResourceConnectorRecord(
                    title=snippet["title"], provider="YouTube", canonical_url=canonical_url, resource_type="video",
                    video_id=video_id, instructor_or_author=snippet.get("channelTitle"), description=snippet["description"],
                    free_access_evidence={"statement": "Public video and embeddable status were returned by the official YouTube API; paid access is not inferred.", "verified_at": datetime.now(timezone.utc)},
                    verification_status="partially_verified", embed_eligibility="allowed" if embeddable else "not_allowed",
                    source_attribution="YouTube Data API", accessed_at=datetime.now(timezone.utc), source_identifier="youtube",
                    thumbnail_url=thumbnail_url, published_at=published_at, embed_url=f"https://www.youtube-nocookie.com/embed/{video_id}" if embeddable else None,
                )
            except (KeyError, TypeError, ValueError):
                continue
            resources.append(resource)
        return ResourceConnectorResponse(state="verified" if resources else "unavailable", resources=resources, failure_category=None if resources else "unavailable")
