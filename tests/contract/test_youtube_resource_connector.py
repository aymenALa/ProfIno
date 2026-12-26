from packages.domain.resource_connectors import ResourceConnectorRequest
from packages.domain.youtube_resource_connector import YouTubeConnectorConfig, YouTubeResourceSourceConnector


class FakeResponse:
    def __init__(self, payload: object, status_code: int = 200) -> None:
        self.status_code = status_code
        self.content = b"fixture"
        self._payload = payload

    def json(self) -> object:
        return self._payload


class FakeTransport:
    def __init__(self, responses: list[FakeResponse]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, dict[str, str], float]] = []

    def get(self, url: str, *, params: dict[str, str], timeout: float) -> FakeResponse:
        self.calls.append((url, params, timeout))
        return self.responses.pop(0)


class RaisingTransport(FakeTransport):
    def __init__(self, error: Exception) -> None:
        super().__init__([])
        self.error = error

    def get(self, url: str, *, params: dict[str, str], timeout: float) -> FakeResponse:
        self.calls.append((url, params, timeout))
        raise self.error


def _search_payload() -> dict[str, object]:
    return {"items": [{"id": {"videoId": "abc12345"}, "snippet": {"title": "Python lesson", "description": "A bounded lesson.", "channelTitle": "Example channel", "publishedAt": "2026-12-25T00:00:00Z", "thumbnails": {"default": {"url": "https://i.ytimg.com/vi/abc12345/default.jpg"}}}}]}


def _details_payload() -> dict[str, object]:
    return {"items": [{"id": "abc12345", "status": {"privacyStatus": "public", "embeddable": True}}]}


def test_youtube_connector_is_disabled_by_default_and_makes_no_request() -> None:
    transport = FakeTransport([])
    connector = YouTubeResourceSourceConnector(YouTubeConnectorConfig(api_key="secret"), transport)
    result = connector.search(ResourceConnectorRequest(source_identifier="youtube", search_terms=["python"]))
    assert connector.state == "disabled"
    assert result.failure_category == "disabled"
    assert transport.calls == []


def test_official_request_and_response_are_bounded_and_normalized() -> None:
    transport = FakeTransport([FakeResponse(_search_payload()), FakeResponse(_details_payload())])
    connector = YouTubeResourceSourceConnector(YouTubeConnectorConfig(enabled=True, api_key="server-only", timeout_seconds=7, max_results=3), transport)
    result = connector.search(ResourceConnectorRequest(source_identifier="youtube", search_terms=["python"], max_results=2))
    assert result.state == "verified"
    assert len(result.resources) == 1
    resource = result.resources[0]
    assert resource.video_id == "abc12345"
    assert resource.canonical_url == "https://www.youtube.com/watch?v=abc12345"
    assert resource.embed_url == "https://www.youtube-nocookie.com/embed/abc12345"
    assert resource.instructor_or_author == "Example channel"
    assert transport.calls[0][0] == "https://www.googleapis.com/youtube/v3/search"
    assert transport.calls[0][1]["type"] == "video"
    assert transport.calls[0][1]["safeSearch"] == "strict"
    assert transport.calls[0][1]["maxResults"] == "2"
    assert transport.calls[0][1]["key"] == "server-only"
    assert transport.calls[0][2] == 7


def test_private_video_and_provider_errors_are_safe() -> None:
    private = {"items": [{"id": "abc12345", "status": {"privacyStatus": "private", "embeddable": False}}]}
    transport = FakeTransport([FakeResponse(_search_payload()), FakeResponse(private)])
    connector = YouTubeResourceSourceConnector(YouTubeConnectorConfig(enabled=True, api_key="server-only"), transport)
    result = connector.search(ResourceConnectorRequest(source_identifier="youtube", search_terms=["python"]))
    assert result.resources == []
    assert result.failure_category == "unavailable"

    transport = FakeTransport([FakeResponse({"error": {"errors": [{"reason": "quotaExceeded"}]}}, status_code=403)])
    connector = YouTubeResourceSourceConnector(YouTubeConnectorConfig(enabled=True, api_key="server-only"), transport)
    result = connector.search(ResourceConnectorRequest(source_identifier="youtube", search_terms=["python"]))
    assert result.failure_category == "quota_exceeded"


def test_invalid_source_and_missing_query_do_not_call_provider() -> None:
    transport = FakeTransport([])
    connector = YouTubeResourceSourceConnector(YouTubeConnectorConfig(enabled=True, api_key="server-only"), transport)
    assert connector.search(ResourceConnectorRequest(source_identifier="documentation", search_terms=["python"])).failure_category == "invalid_input"
    assert connector.search(ResourceConnectorRequest(source_identifier="youtube")).failure_category == "invalid_input"
    assert transport.calls == []


def test_timeout_and_oversized_response_are_safe_categories() -> None:
    connector = YouTubeResourceSourceConnector(YouTubeConnectorConfig(enabled=True, api_key="server-only"), RaisingTransport(TimeoutError()))
    result = connector.search(ResourceConnectorRequest(source_identifier="youtube", search_terms=["python"]))
    assert result.failure_category == "timeout"

    oversized = FakeResponse(_search_payload())
    oversized.content = b"x" * 2_000
    transport = FakeTransport([oversized])
    connector = YouTubeResourceSourceConnector(YouTubeConnectorConfig(enabled=True, api_key="server-only", max_response_bytes=1_024), transport)
    result = connector.search(ResourceConnectorRequest(source_identifier="youtube", search_terms=["python"]))
    assert result.failure_category == "response_too_large"
