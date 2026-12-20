from __future__ import annotations

import logging

from packages.domain.embedding import EmbeddingInput, EmbeddingModelIdentifier, EmbeddingRequest, FakeEmbeddingGateway


def test_fake_embedding_gateway_does_not_log_input_text(caplog) -> None:
    private_text = "private document text must not appear in logs"
    request = EmbeddingRequest(
        model=EmbeddingModelIdentifier(provider="fake", model="deterministic-v1"),
        input=EmbeddingInput(input_id="safe-id", text=private_text),
        dimension=8,
    )

    with caplog.at_level(logging.DEBUG):
        FakeEmbeddingGateway(dimension=8).embed(request)

    assert private_text not in caplog.text
