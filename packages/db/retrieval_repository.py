from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Callable
from uuid import UUID

import httpx

from packages.domain.document import DocumentOwner
from packages.domain.embedding import EmbeddingVector
from packages.domain.retrieval import (
    HybridRetrievalResponse,
    KeywordSearchResult,
    RetrievalError,
    RetrievalFilters,
    RetrievalMalformedResponse,
    RetrievalProviderTimeout,
    RetrievalProviderUnavailable,
    RetrievalRequest,
    RetrievalProvenance,
    VectorSearchResult,
    hybrid_retrieve,
    normalize_keyword_query,
)

from .document_chunk_repository import _build_supabase_chunk_client, vector_literal


RetrievalClientBuilder = Callable[[str], Any]
_RESULT_COLUMNS = (
    "id,document_id,chunk_key,ordinal,content,content_hash,page_number,section_heading,"
    "start_offset,end_offset,source_format"
)


def _safe_error(error: Exception) -> RetrievalError:
    if isinstance(error, (httpx.TimeoutException, TimeoutError)) or "timeout" in type(error).__name__.lower():
        return RetrievalProviderTimeout()
    return RetrievalProviderUnavailable()


def _rows(response: Any) -> list[Mapping[str, Any]]:
    data = getattr(response, "data", None)
    if data is None and isinstance(response, Mapping):
        data = response.get("data")
    if data is None:
        return []
    if not isinstance(data, list) or any(not isinstance(row, Mapping) for row in data):
        raise RetrievalMalformedResponse()
    return list(data)


def _result(row: Mapping[str, Any], score_field: str, score: Any) -> KeywordSearchResult | VectorSearchResult:
    try:
        provenance = RetrievalProvenance(
            document_id=UUID(str(row["document_id"])),
            chunk_id=UUID(str(row["id"])),
            chunk_key=str(row["chunk_key"]),
            ordinal=int(row["ordinal"]),
            page_number=row.get("page_number"),
            section=row.get("section_heading"),
            source_format=str(row.get("source_format") or "text"),
            content_sha256=str(row["content_hash"]),
            start_offset=int(row.get("start_offset") or 0),
            end_offset=int(row.get("end_offset") or len(str(row["content"]))),
        )
        if score_field == "keyword_score":
            return KeywordSearchResult(content=str(row["content"]), provenance=provenance, keyword_score=float(score))
        return VectorSearchResult(content=str(row["content"]), provenance=provenance, vector_score=float(score))
    except Exception:
        raise RetrievalMalformedResponse() from None


class SupabaseRetrievalRepository:
    """Caller-scoped retrieval using PostgREST full-text search and a SQL RPC."""

    def __init__(self, settings: Any, *, client_builder: RetrievalClientBuilder | None = None) -> None:
        self._settings = settings
        self._client_builder = client_builder or (lambda token: _build_supabase_chunk_client(settings, token))

    def _client(self, access_token: str | None) -> Any:
        if not access_token:
            raise RetrievalProviderUnavailable()
        try:
            return self._client_builder(access_token)
        except RetrievalError:
            raise
        except Exception as error:
            raise _safe_error(error) from None

    def keyword_search(self, request: RetrievalRequest, *, owner: DocumentOwner, access_token: str | None = None) -> list[KeywordSearchResult]:
        normalized_query = normalize_keyword_query(request.query)
        if not normalized_query:
            return []
        client = self._client(access_token)
        try:
            response = client.rpc(
                "search_document_chunks_keyword",
                {
                    "query_text": normalized_query,
                    "match_owner_id": str(owner.principal_id),
                    "match_count": request.top_k,
                    "match_document_ids": [str(value) for value in request.filters.document_ids],
                    "match_conversation_id": str(request.filters.conversation_id) if request.filters.conversation_id else None,
                    "match_status": request.filters.status.value if request.filters.status else None,
                    "match_source_type": request.filters.source_type.value if request.filters.source_type else None,
                },
            ).execute()
            rows = _rows(response)
            return [_result(row, "keyword_score", float(row.get("keyword_score", 0.0))) for row in rows]
        except RetrievalError:
            raise
        except Exception as error:
            raise _safe_error(error) from None

    def vector_search(self, request: RetrievalRequest, *, owner: DocumentOwner, query_vector: EmbeddingVector, access_token: str | None = None) -> list[VectorSearchResult]:
        if query_vector.dimension != self._settings.embedding_dimension:
            raise RetrievalMalformedResponse()
        client = self._client(access_token)
        try:
            response = client.rpc(
                "match_document_chunks",
                {
                    "query_embedding": vector_literal(query_vector.values),
                    "match_owner_id": str(owner.principal_id),
                    "match_count": request.top_k,
                    "match_document_ids": [str(value) for value in request.filters.document_ids],
                    "match_conversation_id": str(request.filters.conversation_id) if request.filters.conversation_id else None,
                    "match_status": request.filters.status.value if request.filters.status else None,
                    "match_source_type": request.filters.source_type.value if request.filters.source_type else None,
                },
            ).execute()
            return [_result(row, "vector_score", row.get("similarity", 0.0)) for row in _rows(response)]
        except RetrievalError:
            raise
        except Exception as error:
            raise _safe_error(error) from None

    def retrieve(
        self,
        request: RetrievalRequest,
        *,
        owner: DocumentOwner,
        query_vector: EmbeddingVector | None = None,
        access_token: str | None = None,
    ) -> HybridRetrievalResponse:
        return hybrid_retrieve(
            self,
            request,
            owner=owner,
            query_vector=query_vector,
            access_token=access_token,
        )

    @staticmethod
    def _apply_filters(query: Any, filters: RetrievalFilters) -> Any:
        if filters.document_ids:
            query = query.in_("document_id", [str(value) for value in filters.document_ids])
        if filters.conversation_id:
            query = query.eq("documents.conversation_id", str(filters.conversation_id))
        if filters.status:
            query = query.eq("documents.status", filters.status.value)
        if filters.source_type:
            query = query.eq("documents.source_type", filters.source_type.value)
        return query
