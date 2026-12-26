# YouTube resource connector

Task 37 adds a backend-only adapter for the official YouTube Data API. It is disabled by default and accepts a server-side `YOUTUBE_DATA_API_KEY` only when `YOUTUBE_CONNECTOR_ENABLED=true`. The key is held as `SecretStr`, is sent only to `www.googleapis.com/youtube/v3/search` and `/videos`, and is never returned to the frontend or written to logs.

The adapter uses bounded strict-search requests, a bounded response size, a maximum result count, `safeSearch=strict`, and no redirect following. It never scrapes pages, downloads videos, or accepts provider URLs as request destinations. Search results are checked through the official video-details endpoint; private or unavailable videos are discarded. Public/embeddable status is reported as partially verified, and paid access is never inferred.

Canonical watch URLs, optional no-cookie embed URLs, thumbnails, channel names, descriptions, and publication dates are normalized into the existing connector record. The adapter does not persist results or expose a public route. Live calls occur only when explicitly configured; tests use an injected fake transport. Scraping and downloading remain prohibited, and roadmap.sh remains link-only with no content retrieval.
