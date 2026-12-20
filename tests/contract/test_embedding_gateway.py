from __future__ import annotations

import json
import socket

import pytest
from pydantic import ValidationError

from packages.domain.embedding import (
    BatchEmbeddingRequest,
    EmbeddingBatchSizeLimitExceeded,
    EmbeddingDimensionMismatch,
    EmbeddingInput,
    EmbeddingInputSizeLimitExceeded,
    EmbeddingModelIdentifier,
    EmbeddingProviderTimeout,
    EmbeddingProviderUnavailable,
    EmbeddingRequest,
    FakeEmbeddingGateway,
    MalformedEmbeddingResponse,
)


MODEL = EmbeddingModelIdentifier(provider="fake", model="deterministic-v1")


def request(text: str = "small deterministic input", input_id: str = "one", dimension: int = 8) -> EmbeddingRequest:
    return EmbeddingRequest(
        model=MODEL,
        input=EmbeddingInput(input_id=input_id, text=text),
        dimension=dimension,
        max_input_chars=100,
    )


def test_single_embedding_is_deterministic_and_dimensioned() -> None:
    gateway = FakeEmbeddingGateway(dimension=8)
    first = gateway.embed(request(), request_id="embedding-1")
    second = gateway.embed(request(), request_id="embedding-1")

    assert first.model_dump(mode="json") == second.model_dump(mode="json")
    assert first.input_id == "one"
    assert len(first.vector.values) == 8
    assert all(-1.0 <= value <= 1.0 for value in first.vector.values)
    assert first.usage.input_count == 1


def test_batch_embedding_preserves_input_order_and_usage() -> None:
    gateway = FakeEmbeddingGateway(dimension=4, max_batch_size=3)
    result = gateway.embed_batch(
        BatchEmbeddingRequest(
            model=MODEL,
            inputs=[
                EmbeddingInput(input_id="first", text="alpha"),
                EmbeddingInput(input_id="second", text="beta"),
            ],
            dimension=4,
            max_input_chars=100,
            max_batch_size=3,
        )
    )

    assert [item.input_id for item in result.embeddings] == ["first", "second"]
    assert result.usage.input_count == 2
    assert result.usage.input_characters == len("alpha") + len("beta")
    assert result.embeddings[0].vector.values != result.embeddings[1].vector.values


def test_empty_and_oversized_inputs_are_rejected() -> None:
    with pytest.raises(ValidationError):
        EmbeddingInput(input_id="empty", text=" ")
    with pytest.raises(ValidationError, match="maximum character limit"):
        EmbeddingRequest(
            model=MODEL,
            input=EmbeddingInput(input_id="large", text="x" * 11),
            dimension=8,
            max_input_chars=10,
        )

    gateway = FakeEmbeddingGateway(dimension=8, max_input_chars=10)
    with pytest.raises(EmbeddingInputSizeLimitExceeded):
        gateway.embed(request("x" * 11))


def test_batch_and_dimension_limits_are_enforced() -> None:
    gateway = FakeEmbeddingGateway(dimension=8, max_batch_size=1)
    batch = BatchEmbeddingRequest(
        model=MODEL,
        inputs=[EmbeddingInput(input_id="one", text="one"), EmbeddingInput(input_id="two", text="two")],
        dimension=8,
        max_input_chars=100,
        max_batch_size=2,
    )
    with pytest.raises(EmbeddingBatchSizeLimitExceeded):
        gateway.embed_batch(batch)
    with pytest.raises(EmbeddingDimensionMismatch):
        gateway.embed(request(dimension=4))


@pytest.mark.parametrize(
    ("failure", "error_type"),
    [
        ("timeout", EmbeddingProviderTimeout),
        ("unavailable", EmbeddingProviderUnavailable),
        ("invalid_response", MalformedEmbeddingResponse),
    ],
)
def test_fake_provider_failures_are_safe(failure: str, error_type: type[Exception]) -> None:
    with pytest.raises(error_type) as error:
        FakeEmbeddingGateway(dimension=8, failure=failure).embed(request())
    assert "small deterministic input" not in str(error.value)
    assert "secret" not in str(error.value).lower()


def test_embedding_contract_rejects_undeclared_credentials_and_network(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValidationError):
        EmbeddingRequest(**request().model_dump(), api_key="secret")

    def fail_socket(*args, **kwargs):
        raise AssertionError("the fake embedding gateway must not open a socket")

    monkeypatch.setattr(socket, "socket", fail_socket)
    FakeEmbeddingGateway(dimension=8).embed(request())


def test_embedding_serialization_contains_no_credentials() -> None:
    payload = json.dumps(request().model_dump(mode="json"))
    assert all(secret not in payload for secret in ("api_key", "access_token", "service_role_key"))
