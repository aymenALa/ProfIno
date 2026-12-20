from __future__ import annotations

import hashlib
import math
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


MAX_EMBEDDING_DIMENSION = 4_096
MIN_VECTOR_VALUE = -1.0
MAX_VECTOR_VALUE = 1.0
DEFAULT_EMBEDDING_DIMENSION = 32
DEFAULT_MAX_INPUT_CHARS = 100_000
DEFAULT_MAX_BATCH_SIZE = 32


class EmbeddingModelIdentifier(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1, max_length=64)
    model: str = Field(min_length=1, max_length=128)


class EmbeddingInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input_id: str = Field(min_length=1, max_length=128)
    text: str = Field(min_length=1)

    @field_validator("text")
    @classmethod
    def reject_blank_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("embedding input must contain non-whitespace characters")
        return value


class EmbeddingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: EmbeddingModelIdentifier
    input: EmbeddingInput
    dimension: int = Field(gt=0, le=MAX_EMBEDDING_DIMENSION)
    max_input_chars: int = Field(default=DEFAULT_MAX_INPUT_CHARS, gt=0)

    @model_validator(mode="after")
    def validate_input_size(self) -> EmbeddingRequest:
        if len(self.input.text) > self.max_input_chars:
            raise ValueError("embedding input exceeds the maximum character limit")
        return self


class BatchEmbeddingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: EmbeddingModelIdentifier
    inputs: list[EmbeddingInput] = Field(min_length=1)
    dimension: int = Field(gt=0, le=MAX_EMBEDDING_DIMENSION)
    max_input_chars: int = Field(default=DEFAULT_MAX_INPUT_CHARS, gt=0)
    max_batch_size: int = Field(default=DEFAULT_MAX_BATCH_SIZE, gt=0)

    @model_validator(mode="after")
    def validate_batch(self) -> BatchEmbeddingRequest:
        if len(self.inputs) > self.max_batch_size:
            raise ValueError("embedding batch exceeds the maximum batch size")
        if any(len(item.text) > self.max_input_chars for item in self.inputs):
            raise ValueError("embedding input exceeds the maximum character limit")
        return self


class EmbeddingVector(BaseModel):
    model_config = ConfigDict(extra="forbid")

    values: list[float] = Field(min_length=1, max_length=MAX_EMBEDDING_DIMENSION)
    dimension: int = Field(gt=0, le=MAX_EMBEDDING_DIMENSION)

    @field_validator("values")
    @classmethod
    def validate_values(cls, values: list[float]) -> list[float]:
        if any(not math.isfinite(value) for value in values):
            raise ValueError("embedding vector values must be finite")
        if any(value < MIN_VECTOR_VALUE or value > MAX_VECTOR_VALUE for value in values):
            raise ValueError("embedding vector values are outside the supported range")
        return values

    @model_validator(mode="after")
    def validate_dimension(self) -> EmbeddingVector:
        if len(self.values) != self.dimension:
            raise ValueError("embedding vector length does not match its dimension")
        return self


class EmbeddingUsage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input_count: int = Field(ge=1)
    input_characters: int = Field(ge=1)


class EmbeddingProviderMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1, max_length=64)
    model: str = Field(min_length=1, max_length=128)
    request_id: str | None = Field(default=None, max_length=128)


class EmbeddingResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input_id: str = Field(min_length=1, max_length=128)
    vector: EmbeddingVector
    usage: EmbeddingUsage
    provider: EmbeddingProviderMetadata


class BatchEmbeddingResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    embeddings: list[EmbeddingResponse] = Field(min_length=1)
    usage: EmbeddingUsage
    provider: EmbeddingProviderMetadata


class EmbeddingError(Exception):
    error_code = "EMBEDDING_ERROR"
    retryable = False


class EmbeddingProviderDisabled(EmbeddingError):
    error_code = "EMBEDDING_PROVIDER_DISABLED"


class InvalidEmbeddingInput(EmbeddingError):
    error_code = "EMBEDDING_INVALID_INPUT"


class EmbeddingInputSizeLimitExceeded(EmbeddingError):
    error_code = "EMBEDDING_INPUT_SIZE_LIMIT"


class EmbeddingBatchSizeLimitExceeded(EmbeddingError):
    error_code = "EMBEDDING_BATCH_SIZE_LIMIT"


class UnsupportedEmbeddingModel(EmbeddingError):
    error_code = "EMBEDDING_MODEL_UNSUPPORTED"


class EmbeddingDimensionMismatch(EmbeddingError):
    error_code = "EMBEDDING_DIMENSION_MISMATCH"


class EmbeddingProviderTimeout(EmbeddingError):
    error_code = "EMBEDDING_PROVIDER_TIMEOUT"
    retryable = True


class EmbeddingProviderUnavailable(EmbeddingError):
    error_code = "EMBEDDING_PROVIDER_UNAVAILABLE"
    retryable = True


class MalformedEmbeddingResponse(EmbeddingError):
    error_code = "EMBEDDING_RESPONSE_MALFORMED"


class EmbeddingQuotaExceeded(EmbeddingError):
    error_code = "EMBEDDING_QUOTA_EXCEEDED"
    retryable = True


class EmbeddingGateway(Protocol):
    def embed(
        self, request: EmbeddingRequest, *, request_id: str | None = None
    ) -> EmbeddingResponse: ...

    def embed_batch(
        self, request: BatchEmbeddingRequest, *, request_id: str | None = None
    ) -> BatchEmbeddingResponse: ...


class DisabledEmbeddingGateway:
    def embed(self, request: EmbeddingRequest, *, request_id: str | None = None) -> EmbeddingResponse:
        raise EmbeddingProviderDisabled("The embedding provider is disabled.")

    def embed_batch(
        self, request: BatchEmbeddingRequest, *, request_id: str | None = None
    ) -> BatchEmbeddingResponse:
        raise EmbeddingProviderDisabled("The embedding provider is disabled.")


class FakeEmbeddingGateway:
    """Deterministic test gateway; vectors have no semantic quality guarantee."""

    def __init__(
        self,
        *,
        model_name: str = "deterministic-v1",
        dimension: int = DEFAULT_EMBEDDING_DIMENSION,
        max_input_chars: int = DEFAULT_MAX_INPUT_CHARS,
        max_batch_size: int = DEFAULT_MAX_BATCH_SIZE,
        timeout_seconds: float = 30.0,
        failure: str | None = None,
    ) -> None:
        if dimension <= 0 or dimension > MAX_EMBEDDING_DIMENSION:
            raise InvalidEmbeddingInput("The embedding dimension is invalid.")
        if max_input_chars <= 0 or max_batch_size <= 0 or timeout_seconds <= 0:
            raise InvalidEmbeddingInput("The embedding limits are invalid.")
        if failure not in {None, "timeout", "unavailable", "invalid_response"}:
            raise InvalidEmbeddingInput("The fake embedding failure mode is unsupported.")
        self._dimension = dimension
        self._model_name = model_name
        self._max_input_chars = max_input_chars
        self._max_batch_size = max_batch_size
        self._timeout_seconds = timeout_seconds
        self._failure = failure

    def embed(self, request: EmbeddingRequest, *, request_id: str | None = None) -> EmbeddingResponse:
        self._validate_request(request)
        return self._embed_one(request.model, request.input, request.dimension, request_id)

    def embed_batch(
        self, request: BatchEmbeddingRequest, *, request_id: str | None = None
    ) -> BatchEmbeddingResponse:
        self._validate_batch_request(request)
        embeddings = [
            self._embed_one(request.model, item, request.dimension, request_id)
            for item in request.inputs
        ]
        return BatchEmbeddingResponse(
            embeddings=embeddings,
            usage=EmbeddingUsage(
                input_count=len(request.inputs),
                input_characters=sum(len(item.text) for item in request.inputs),
            ),
            provider=self._provider_metadata(request.model, request_id),
        )

    def _embed_one(
        self,
        model: EmbeddingModelIdentifier,
        item: EmbeddingInput,
        dimension: int,
        request_id: str | None,
    ) -> EmbeddingResponse:
        self._validate_model(model, dimension)
        self._simulate_failure()
        values = [self._value(item.text, index) for index in range(dimension)]
        vector = EmbeddingVector(values=values, dimension=dimension)
        return EmbeddingResponse(
            input_id=item.input_id,
            vector=vector,
            usage=EmbeddingUsage(input_count=1, input_characters=len(item.text)),
            provider=self._provider_metadata(model, request_id),
        )

    def _validate_request(self, request: EmbeddingRequest) -> None:
        if request.dimension != self._dimension:
            raise EmbeddingDimensionMismatch("The requested embedding dimension is unsupported.")
        if len(request.input.text) > self._max_input_chars:
            raise EmbeddingInputSizeLimitExceeded("The embedding input exceeds the configured limit.")

    def _validate_batch_request(self, request: BatchEmbeddingRequest) -> None:
        if request.dimension != self._dimension:
            raise EmbeddingDimensionMismatch("The requested embedding dimension is unsupported.")
        if len(request.inputs) > self._max_batch_size:
            raise EmbeddingBatchSizeLimitExceeded("The embedding batch exceeds the configured limit.")
        if any(len(item.text) > self._max_input_chars for item in request.inputs):
            raise EmbeddingInputSizeLimitExceeded("The embedding input exceeds the configured limit.")

    def _validate_model(self, model: EmbeddingModelIdentifier, dimension: int) -> None:
        if model.provider != "fake" or model.model != self._model_name:
            raise UnsupportedEmbeddingModel("The deterministic gateway supports only its fake model.")
        if dimension <= 0 or dimension > MAX_EMBEDDING_DIMENSION:
            raise EmbeddingDimensionMismatch("The embedding dimension is invalid.")

    def _simulate_failure(self) -> None:
        if self._failure == "timeout":
            raise EmbeddingProviderTimeout("The fake embedding provider timed out.")
        if self._failure == "unavailable":
            raise EmbeddingProviderUnavailable("The fake embedding provider is unavailable.")
        if self._failure == "invalid_response":
            raise MalformedEmbeddingResponse("The fake embedding response was malformed.")

    @staticmethod
    def _value(text: str, index: int) -> float:
        digest = hashlib.sha256(f"profino-embedding-v1:{index}:{text}".encode("utf-8")).digest()
        integer = int.from_bytes(digest[:8], "big")
        return (integer / ((1 << 64) - 1)) * 2.0 - 1.0

    @staticmethod
    def _provider_metadata(
        model: EmbeddingModelIdentifier, request_id: str | None
    ) -> EmbeddingProviderMetadata:
        return EmbeddingProviderMetadata(
            provider=model.provider,
            model=model.model,
            request_id=request_id,
        )


def create_embedding_gateway(settings) -> EmbeddingGateway:
    if not settings.embedding_enabled or settings.embedding_provider == "disabled":
        return DisabledEmbeddingGateway()
    if settings.embedding_provider == "fake":
        return FakeEmbeddingGateway(
            model_name=settings.embedding_model,
            dimension=settings.embedding_dimension,
            max_input_chars=settings.embedding_max_input_chars,
            max_batch_size=settings.embedding_max_batch_size,
            timeout_seconds=settings.embedding_request_timeout_seconds,
        )
    raise UnsupportedEmbeddingModel("No adapter is registered for the configured embedding provider.")
