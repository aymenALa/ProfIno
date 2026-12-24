from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from packages.domain.conversation import (
    ChatTurnRequest,
    ChatTurnResponse,
    ChatTurnService,
    ConversationError,
    ConversationOwner,
    ConversationDeletionResponse,
    conversation_display_title,
)

from .contracts import (
    ConversationDeletionResponse as ConversationDeletionContract,
    ConversationHistoryResponse as ConversationHistoryContract,
    ConversationListItem,
    ConversationListResponse as ConversationListContract,
    ConversationMetadataResponse,
    ConversationMessageResponse,
    ConversationRenameRequest,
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


@router.get("/api/v1/conversations", response_model=ConversationListContract)
def list_conversations(
    request: Request,
    limit: int = Query(default=20, ge=1, le=50),
    identity: RequestIdentityContext = Depends(get_request_identity),
    service: ChatTurnService = Depends(get_chat_turn_service),
) -> ConversationListContract:
    try:
        conversations = service.list_conversations(
            owner=_owner_from_identity(identity),
            limit=limit,
            request_id=getattr(request.state, "request_id", "unknown"),
            access_token=get_request_identity_access_token(request),
        )
        return ConversationListContract(
            conversations=[
                ConversationListItem.model_validate({
                    **conversation.model_dump(mode="json", exclude={"owner", "title", "metadata"}),
                    "title": conversation_display_title(conversation),
                })
                for conversation in conversations
            ],
            limit=limit,
            request_id=getattr(request.state, "request_id", "unknown"),
        )
    except ConversationError as error:
        raise _error(request, error) from None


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
            conversation=ConversationMetadataResponse.model_validate({
                **history.conversation.model_dump(mode="json", exclude={"owner"}),
                "title": conversation_display_title(history.conversation),
            }),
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


@router.patch("/api/v1/conversations/{conversation_id}", response_model=ConversationMetadataResponse)
def rename_conversation(
    conversation_id: UUID,
    payload: ConversationRenameRequest,
    request: Request,
    identity: RequestIdentityContext = Depends(get_request_identity),
    service: ChatTurnService = Depends(get_chat_turn_service),
) -> ConversationMetadataResponse:
    try:
        conversation = service.rename_conversation(
            owner=_owner_from_identity(identity),
            conversation_id=conversation_id,
            title=payload.title,
            request_id=getattr(request.state, "request_id", "unknown"),
            access_token=get_request_identity_access_token(request),
        )
        return ConversationMetadataResponse.model_validate({
            **conversation.model_dump(mode="json", exclude={"owner", "metadata"}),
            "title": conversation_display_title(conversation),
        })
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
