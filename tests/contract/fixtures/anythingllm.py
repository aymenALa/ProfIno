"""Deterministic, test-only compatibility fixture for the pinned AnythingLLM shape."""

from __future__ import annotations

import json
from typing import Any

import httpx


PINNED_ENDPOINT_SUFFIX = "/api/v1/workspace/{workspace_slug}/chat"
PINNED_REQUEST_KEYS = ("message", "mode", "sessionId")


class FakeAnythingLLMTransport(httpx.BaseTransport):
    """Returns a fixed response and records only non-sensitive request metadata."""

    def __init__(self, payload: Any | None = None, *, status_code: int = 200, raw_content: bytes | None = None) -> None:
        self.payload = payload if payload is not None else {
            "type": "textResponse",
            "version": "1",
            "textResponse": "A bounded fixture answer.",
            "sources": [{"filename": "Study Notes", "page": 1}],
        }
        self.status_code = status_code
        self.raw_content = raw_content
        self.last_request: dict[str, Any] | None = None

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.last_request = {
            "method": request.method,
            "path": request.url.path,
            "workspace_slug": request.url.path.rsplit("/", 2)[-2],
            "body_keys": sorted(body),
            "message_length": len(body.get("message", "")),
            "authorization_present": bool(request.headers.get("authorization")),
        }
        if self.raw_content is not None:
            return httpx.Response(self.status_code, content=self.raw_content, request=request)
        return httpx.Response(self.status_code, json=self.payload, request=request)


def oversized_sources(count: int = 21) -> list[dict[str, int]]:
    return [{"filename": "Study Notes", "page": 1} for _ in range(count)]
