from datetime import datetime, timezone
from uuid import UUID

import pytest

from packages.domain.saved_learning_resource import SavedLearningResourceInput, SavedLearningResourceValidationError, validate_saved_resource_input


def valid_input() -> SavedLearningResourceInput:
    return SavedLearningResourceInput(
        title="Python functions",
        provider="YouTube",
        canonical_url="https://www.youtube.com/watch?v=abc123",
        resource_type="video",
        language="en",
        description="A bounded explanation.",
        free_access_evidence={"statement": "Public access verified.", "verified_at": datetime.now(timezone.utc)},
        verification_status="verified",
        source_attribution="YouTube Data API",
    )


def test_saved_resource_projection_is_normalized_and_bounded() -> None:
    record = validate_saved_resource_input(valid_input())
    assert record.canonical_url == "https://www.youtube.com/watch?v=abc123"


@pytest.mark.parametrize("url", ["http://www.youtube.com/watch?v=abc123", "https://example.com/item", "https://www.youtube.com/watch?v=abc123&utm_source=x"])
def test_saved_resource_rejects_unapproved_or_unsafe_urls(url: str) -> None:
    record = valid_input()
    record.canonical_url = url
    with pytest.raises(SavedLearningResourceValidationError):
        validate_saved_resource_input(record)


def test_saved_resource_requires_verified_free_evidence() -> None:
    record = valid_input()
    record.free_access_evidence = None
    with pytest.raises(SavedLearningResourceValidationError):
        validate_saved_resource_input(record)
