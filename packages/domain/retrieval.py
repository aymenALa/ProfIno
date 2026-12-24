from __future__ import annotations

import math
import re
from collections.abc import Sequence
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .document import DocumentOwner, DocumentSourceType, DocumentStatus
from .document_chunks import DocumentChunkRecord
from .embedding import EmbeddingVector


MAX_RETRIEVAL_QUERY_CHARS = 4_000
MAX_RETRIEVAL_TOP_K = 50
MAX_DOCUMENT_FILTERS = 50


class RetrievalSearchMode(StrEnum):
    KEYWORD = "keyword"
    VECTOR = "vector"
    HYBRID = "hybrid"


class RetrievalFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: UUID | None = None
    document_ids: list[UUID] = Field(default_factory=list, max_length=MAX_DOCUMENT_FILTERS)
    status: DocumentStatus | None = None
    source_type: DocumentSourceType | None = None


class RetrievalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=MAX_RETRIEVAL_QUERY_CHARS)
    filters: RetrievalFilters = Field(default_factory=RetrievalFilters)
    top_k: int = Field(default=10, gt=0, le=MAX_RETRIEVAL_TOP_K)
    min_score: float = Field(default=0.0, ge=0.0, le=1.0)
    mode: RetrievalSearchMode = RetrievalSearchMode.HYBRID
    keyword_weight: float = Field(default=0.5, ge=0.0, le=1.0)
    vector_weight: float = Field(default=0.5, ge=0.0, le=1.0)
    request_id: str | None = Field(default=None, min_length=1, max_length=128)

    @model_validator(mode="after")
    def validate_request(self) -> RetrievalRequest:
        if not self.query.strip():
            raise ValueError("query must contain non-whitespace characters")
        if self.mode == RetrievalSearchMode.KEYWORD and self.keyword_weight <= 0:
            raise ValueError("keyword mode requires a positive keyword weight")
        if self.mode == RetrievalSearchMode.VECTOR and self.vector_weight <= 0:
            raise ValueError("vector mode requires a positive vector weight")
        if self.mode == RetrievalSearchMode.HYBRID and self.keyword_weight + self.vector_weight <= 0:
            raise ValueError("hybrid mode requires a positive combined weight")
        return self


class RetrievalProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: UUID
    chunk_id: UUID
    chunk_key: str = Field(min_length=1, max_length=128)
    ordinal: int = Field(ge=0)
    page_number: int | None = Field(default=None, ge=1)
    section: str | None = Field(default=None, max_length=512)
    source_format: str = Field(min_length=1, max_length=32)
    content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    start_offset: int = Field(ge=0)
    end_offset: int = Field(ge=0)


class RetrievalResultBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=4_000)
    provenance: RetrievalProvenance


class KeywordSearchResult(RetrievalResultBase):
    keyword_score: float = Field(ge=0.0, le=1.0)


class VectorSearchResult(RetrievalResultBase):
    vector_score: float = Field(ge=0.0, le=1.0)


class FusedRetrievalResult(RetrievalResultBase):
    keyword_score: float | None = Field(default=None, ge=0.0, le=1.0)
    vector_score: float | None = Field(default=None, ge=0.0, le=1.0)
    final_score: float = Field(ge=0.0, le=1.0)
    sources: tuple[RetrievalSearchMode, ...] = Field(min_length=1)


class RetrievalDiagnostics(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str | None = None
    mode: RetrievalSearchMode
    keyword_count: int = Field(ge=0)
    vector_count: int = Field(ge=0)
    fused_count: int = Field(ge=0)


class HybridRetrievalResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    results: list[FusedRetrievalResult]
    diagnostics: RetrievalDiagnostics


class RetrievalError(Exception):
    error_code = "RETRIEVAL_FAILED"
    status_code = 503
    retryable = True


class RetrievalInvalidRequest(RetrievalError):
    error_code = "RETRIEVAL_INVALID_REQUEST"
    status_code = 422
    retryable = False


class RetrievalDimensionMismatch(RetrievalError):
    error_code = "RETRIEVAL_DIMENSION_MISMATCH"
    status_code = 422
    retryable = False


class RetrievalProviderTimeout(RetrievalError):
    error_code = "RETRIEVAL_PROVIDER_TIMEOUT"
    status_code = 504


class RetrievalProviderUnavailable(RetrievalError):
    error_code = "RETRIEVAL_PROVIDER_UNAVAILABLE"


class RetrievalMalformedResponse(RetrievalError):
    error_code = "RETRIEVAL_RESPONSE_MALFORMED"
    status_code = 502
    retryable = False


class Retriever(Protocol):
    def keyword_search(
        self,
        request: RetrievalRequest,
        *,
        owner: DocumentOwner,
        access_token: str | None = None,
    ) -> list[KeywordSearchResult]: ...

    def vector_search(
        self,
        request: RetrievalRequest,
        *,
        owner: DocumentOwner,
        query_vector: EmbeddingVector,
        access_token: str | None = None,
    ) -> list[VectorSearchResult]: ...


class HybridRetriever(Protocol):
    def retrieve(
        self,
        request: RetrievalRequest,
        *,
        owner: DocumentOwner,
        query_vector: EmbeddingVector | None = None,
        access_token: str | None = None,
    ) -> HybridRetrievalResponse: ...


_TOKEN_PATTERN = re.compile(r"[\w]+", re.UNICODE)
_KEYWORD_STOPWORDS = frozenset(
    {
        "a", "about", "an", "and", "are", "as", "at", "be", "by", "can", "could",
        "did", "do", "does", "for", "from", "how", "in", "is", "it", "its", "of",
        "on", "or", "that", "the", "this", "to", "was", "were", "what", "when",
        "where", "which", "who", "why", "with",
    }
)


def _canonical_keyword_token(token: str) -> str:
    """Apply conservative normalization shared by local and hosted keyword search."""

    normalized = token.casefold()
    if len(normalized) > 4 and normalized.endswith("ies"):
        return normalized[:-3] + "y"
    if len(normalized) > 3 and normalized.endswith("s") and not normalized.endswith("ss"):
        return normalized[:-1]
    return normalized


def _keyword_terms(value: str) -> tuple[str, ...]:
    terms: list[str] = []
    seen: set[str] = set()
    for token in _TOKEN_PATTERN.findall(value):
        raw = token.casefold()
        if raw in _KEYWORD_STOPWORDS:
            continue
        normalized = _canonical_keyword_token(raw)
        if normalized and normalized not in seen:
            seen.add(normalized)
            terms.append(normalized)
    return tuple(terms)


def normalize_keyword_query(value: str) -> str:
    """Build a safe OR query for the existing simple-configured hosted RPC.

    The input is reduced to alphanumeric Unicode tokens, so user-supplied
    tsquery operators and punctuation cannot alter the RPC expression. Original
    and conservatively normalized forms are included for hosted content indexed
    with the simple text-search configuration.
    """

    variants: list[str] = []
    seen: set[str] = set()
    for token in _TOKEN_PATTERN.findall(value):
        raw = token.casefold()
        if raw in _KEYWORD_STOPWORDS:
            continue
        normalized = _canonical_keyword_token(raw)
        for variant in (raw, normalized):
            if variant and variant not in seen:
                seen.add(variant)
                variants.append(variant)
    return " OR ".join(variants)


def _tokens(value: str) -> set[str]:
    return set(_keyword_terms(value))


def _provenance(record: DocumentChunkRecord) -> RetrievalProvenance:
    metadata = record.chunk.metadata
    return RetrievalProvenance(
        document_id=metadata.document_id,
        chunk_id=record.id,
        chunk_key=metadata.chunk_id,
        ordinal=metadata.ordinal,
        page_number=metadata.page_number,
        section=metadata.section,
        source_format=metadata.source_format,
        content_sha256=metadata.content_sha256,
        start_offset=metadata.start_char,
        end_offset=metadata.end_char,
    )


def _cosine(left: EmbeddingVector, right: EmbeddingVector) -> float:
    if left.dimension != right.dimension:
        raise RetrievalDimensionMismatch()
    denominator = math.sqrt(sum(value * value for value in left.values)) * math.sqrt(
        sum(value * value for value in right.values)
    )
    if denominator == 0:
        return 0.0
    return max(0.0, min(1.0, (sum(a * b for a, b in zip(left.values, right.values)) / denominator + 1) / 2))


def _matches_filters(record: DocumentChunkRecord, filters: RetrievalFilters) -> bool:
    metadata = record.chunk.metadata
    if filters.document_ids and metadata.document_id not in filters.document_ids:
        return False
    # Document status/source/conversation metadata is deliberately optional in the
    # chunk record. Supabase applies these filters in its joined query; in-memory
    # records without that context cannot be mistaken for a match.
    context = getattr(record, "document_context", {})
    for field, expected in (("conversation_id", filters.conversation_id), ("status", filters.status), ("source_type", filters.source_type)):
        if expected is not None and str(context.get(field)) != str(expected):
            return False
    return True


def hybrid_retrieve(
    retriever: Retriever,
    request: RetrievalRequest,
    *,
    owner: DocumentOwner,
    query_vector: EmbeddingVector | None = None,
    access_token: str | None = None,
) -> HybridRetrievalResponse:
    """Run deterministic keyword/vector retrieval and fusion over any ``Retriever``."""

    if request.mode in {RetrievalSearchMode.VECTOR, RetrievalSearchMode.HYBRID} and query_vector is None:
        raise RetrievalInvalidRequest("a query vector is required for vector retrieval")
    keywords = (
        retriever.keyword_search(request, owner=owner, access_token=access_token)
        if request.mode in {RetrievalSearchMode.KEYWORD, RetrievalSearchMode.HYBRID}
        else []
    )
    vectors = (
        retriever.vector_search(request, owner=owner, query_vector=query_vector, access_token=access_token)
        if request.mode in {RetrievalSearchMode.VECTOR, RetrievalSearchMode.HYBRID}
        else []
    )
    keyword_by_id = {item.provenance.chunk_id: item for item in keywords}
    vector_by_id = {item.provenance.chunk_id: item for item in vectors}
    ids = set(keyword_by_id) | set(vector_by_id)
    weight_total = (request.keyword_weight if keywords else 0) + (request.vector_weight if vectors else 0)
    fused: list[FusedRetrievalResult] = []
    for chunk_id in ids:
        keyword = keyword_by_id.get(chunk_id)
        vector = vector_by_id.get(chunk_id)
        provenance = keyword.provenance if keyword else vector.provenance
        final = (
            (
                (request.keyword_weight * (keyword.keyword_score if keyword else 0))
                + (request.vector_weight * (vector.vector_score if vector else 0))
            )
            / weight_total
            if weight_total
            else 0
        )
        if final < request.min_score:
            continue
        fused.append(
            FusedRetrievalResult(
                content=(keyword or vector).content,
                provenance=provenance,
                keyword_score=keyword.keyword_score if keyword else None,
                vector_score=vector.vector_score if vector else None,
                final_score=final,
                sources=tuple(
                    mode
                    for mode, present in ((RetrievalSearchMode.KEYWORD, keyword), (RetrievalSearchMode.VECTOR, vector))
                    if present
                ),
            )
        )
    fused.sort(
        key=lambda item: (
            -item.final_score,
            str(item.provenance.document_id),
            item.provenance.ordinal,
            str(item.provenance.chunk_id),
        )
    )
    fused = fused[: request.top_k]
    return HybridRetrievalResponse(
        results=fused,
        diagnostics=RetrievalDiagnostics(
            request_id=request.request_id,
            mode=request.mode,
            keyword_count=len(keywords),
            vector_count=len(vectors),
            fused_count=len(fused),
        ),
    )


class InMemoryHybridRetriever(Retriever, HybridRetriever):
    """Deterministic retrieval over caller-scoped chunk records; never uses a network."""

    def __init__(self, records: Sequence[DocumentChunkRecord] | object) -> None:
        self._records_source = records

    def _records(self, owner: DocumentOwner) -> list[DocumentChunkRecord]:
        if hasattr(self._records_source, "list_by_owner"):
            return list(self._records_source.list_by_owner(owner=owner))
        return [record for record in self._records_source if record.owner.key() == owner.key()]

    def keyword_search(self, request: RetrievalRequest, *, owner: DocumentOwner, access_token: str | None = None) -> list[KeywordSearchResult]:
        query_tokens = _tokens(request.query)
        if not query_tokens:
            return []
        results: list[KeywordSearchResult] = []
        for record in self._records(owner):
            if not _matches_filters(record, request.filters):
                continue
            overlap = len(query_tokens & _tokens(record.chunk.content))
            score = overlap / len(query_tokens)
            if overlap and score >= request.min_score:
                results.append(KeywordSearchResult(content=record.chunk.content, provenance=_provenance(record), keyword_score=score))
        return sorted(results, key=lambda item: (-item.keyword_score, str(item.provenance.document_id), item.provenance.ordinal, str(item.provenance.chunk_id)))[: request.top_k]

    def vector_search(self, request: RetrievalRequest, *, owner: DocumentOwner, query_vector: EmbeddingVector, access_token: str | None = None) -> list[VectorSearchResult]:
        results: list[VectorSearchResult] = []
        for record in self._records(owner):
            if record.embedding is None or not _matches_filters(record, request.filters):
                continue
            score = _cosine(query_vector, record.embedding)
            if score >= request.min_score:
                results.append(VectorSearchResult(content=record.chunk.content, provenance=_provenance(record), vector_score=score))
        return sorted(results, key=lambda item: (-item.vector_score, str(item.provenance.document_id), item.provenance.ordinal, str(item.provenance.chunk_id)))[: request.top_k]

    def retrieve(self, request: RetrievalRequest, *, owner: DocumentOwner, query_vector: EmbeddingVector | None = None, access_token: str | None = None) -> HybridRetrievalResponse:
        return hybrid_retrieve(
            self,
            request,
            owner=owner,
            query_vector=query_vector,
            access_token=access_token,
        )
