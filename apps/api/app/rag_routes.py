from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from packages.domain.rag import RAGChatRequest, RAGChatResponse, RAGError, RAGChatService

from .contracts import ErrorResponse
from .request_identity import RequestIdentityContext, get_request_identity, get_request_identity_access_token
from .conversation_routes import _owner_from_identity


router = APIRouter()


def get_rag_chat_service(request: Request) -> RAGChatService:
    return request.app.state.rag_chat_service


def _error(request: Request, error: RAGError) -> HTTPException:
    payload = ErrorResponse(
        error_code=error.error_code,
        message=error.message,
        request_id=getattr(request.state, "request_id", "unknown"),
        retryable=error.retryable,
    )
    return HTTPException(status_code=error.status_code, detail=payload.model_dump(mode="json"))


@router.post("/api/v1/conversations/rag-turns", response_model=RAGChatResponse, status_code=201)
def create_rag_turn(
    request: Request,
    payload: RAGChatRequest,
    identity: RequestIdentityContext = Depends(get_request_identity),
    service: RAGChatService = Depends(get_rag_chat_service),
) -> RAGChatResponse:
    try:
        return service.execute(
            owner=_owner_from_identity(identity),
            request=payload,
            request_id=getattr(request.state, "request_id", "unknown"),
            access_token=get_request_identity_access_token(request),
        )
    except RAGError as error:
        raise _error(request, error) from None
