from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from packages.domain.conversation import (
    ChatTurnRequest,
    ChatTurnResponse,
    ChatTurnService,
    ConversationError,
    ConversationOwner,
)

from .contracts import ErrorResponse
from .request_identity import RequestIdentityContext, get_request_identity


router = APIRouter()


def get_chat_turn_service(request: Request) -> ChatTurnService:
    return request.app.state.chat_turn_service


def _owner(identity: RequestIdentityContext) -> ConversationOwner:
    return ConversationOwner(
        principal_type=identity.principal_type,
        principal_id=identity.principal_id,
        session_id=identity.session_id,
    )


def _error(request: Request, error: ConversationError) -> HTTPException:
    payload = ErrorResponse(
        error_code=error.error_code,
        message=error.message,
        request_id=getattr(request.state, "request_id", "unknown"),
        retryable=error.retryable,
    )
    return HTTPException(status_code=error.status_code, detail=payload.model_dump(mode="json"))


@router.post("/api/v1/conversations/turns", response_model=ChatTurnResponse, status_code=201)
def create_chat_turn(
    request: Request,
    payload: ChatTurnRequest,
    identity: RequestIdentityContext = Depends(get_request_identity),
    service: ChatTurnService = Depends(get_chat_turn_service),
) -> ChatTurnResponse:
    try:
        return service.execute(
            owner=_owner(identity),
            request=payload,
            request_id=getattr(request.state, "request_id", "unknown"),
        )
    except ConversationError as error:
        raise _error(request, error) from None
