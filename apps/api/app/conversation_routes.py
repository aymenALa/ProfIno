from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request

from packages.domain.conversation import (
    ChatTurnRequest,
    ChatTurnResponse,
    ChatTurnService,
    ConversationError,
    ConversationOwner,
    ConversationDeletionResponse,
)

from .contracts import (
    ConversationDeletionResponse as ConversationDeletionContract,
    ConversationHistoryResponse as ConversationHistoryContract,
    ConversationMetadataResponse,
    ConversationMessageResponse,
    ErrorResponse,
)
from .request_identity import (
    RequestIdentityContext,
    get_request_identity,
    get_request_identity_access_token,
)


router = APIRouter()


def get_chat_turn_service(request: Request) -> ChatTurnService:
    return request.app.state.chat_turn_service


def _error(request: Request, error: ConversationError) -> HTTPException:
    payload = ErrorResponse(
        error_code=error.error_code,
        message=error.message,
        request_id=getattr(request.state, "request_id", "unknown"),
        retryable=error.retryable,
    )
    return HTTPException(status_code=error.status_code, detail=payload.model_dump(mode="json"))


def _owner_from_identity(identity: RequestIdentityContext) -> ConversationOwner:
    return ConversationOwner(
        principal_type=identity.principal_type,
        principal_id=identity.principal_id,
        session_id=identity.session_id,
    )


@router.post("/api/v1/conversations/turns", response_model=ChatTurnResponse, status_code=201)
def create_chat_turn(
    request: Request,
    payload: ChatTurnRequest,
    identity: RequestIdentityContext = Depends(get_request_identity),
    service: ChatTurnService = Depends(get_chat_turn_service),
) -> ChatTurnResponse:
    try:
        return service.execute(
            owner=_owner_from_identity(identity),
            request=payload,
            request_id=getattr(request.state, "request_id", "unknown"),
            access_token=get_request_identity_access_token(request),
        )
    except ConversationError as error:
        raise _error(request, error) from None


@router.get("/api/v1/conversations/{conversation_id}", response_model=ConversationHistoryContract)
def get_conversation_history(
    conversation_id: UUID,
    request: Request,
    identity: RequestIdentityContext = Depends(get_request_identity),
    service: ChatTurnService = Depends(get_chat_turn_service),
) -> ConversationHistoryContract:
    try:
        history = service.history(
            owner=_owner_from_identity(identity),
            conversation_id=conversation_id,
            request_id=getattr(request.state, "request_id", "unknown"),
            access_token=get_request_identity_access_token(request),
        )
        return ConversationHistoryContract(
            conversation=ConversationMetadataResponse.model_validate(
                history.conversation.model_dump(mode="json", exclude={"owner"})
            ),
            messages=[
                ConversationMessageResponse.model_validate(
                    message.model_dump(mode="json", exclude={"owner", "usage"})
                )
                for message in history.messages
            ],
            request_id=history.request_id,
        )
    except ConversationError as error:
        raise _error(request, error) from None


@router.delete("/api/v1/conversations/{conversation_id}", response_model=ConversationDeletionContract)
def delete_conversation(
    conversation_id: UUID,
    request: Request,
    identity: RequestIdentityContext = Depends(get_request_identity),
    service: ChatTurnService = Depends(get_chat_turn_service),
) -> ConversationDeletionContract:
    try:
        result = service.delete(
            owner=_owner_from_identity(identity),
            conversation_id=conversation_id,
            request_id=getattr(request.state, "request_id", "unknown"),
            access_token=get_request_identity_access_token(request),
        )
        return ConversationDeletionContract(
            status=result.status,
            conversation_id=str(result.conversation_id),
            request_id=result.request_id,
        )
    except ConversationError as error:
        raise _error(request, error) from None
