from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import ValidationError

from packages.domain.conversation import (
    ChatTurnRequest,
    ChatTurnService,
    ChatGenerationFailed,
    ConversationNotFound,
    ConversationOwner,
    ConversationOwnershipDenied,
    InMemoryConversationRepository,
    InMemoryMessageRepository,
    conversation_display_title,
    derive_conversation_title,
    InvalidConversationTitle,
)
from packages.domain.llm import FakeLLMGateway
from packages.domain.quota import InMemoryQuotaRepository, QuotaService


def _owner(session_id=None) -> ConversationOwner:
    return ConversationOwner(
        principal_type="anonymous",
        principal_id=uuid4(),
        session_id=session_id or uuid4(),
    )


def _service(gateway=None, token_limit=10_000):
    quota = QuotaService(InMemoryQuotaRepository(), request_limit_per_minute=10, token_limit_per_day=token_limit)
    return ChatTurnService(
        InMemoryConversationRepository(),
        InMemoryMessageRepository(),
        gateway or FakeLLMGateway(quota_service=quota),
        quota,
    )


def test_conversation_and_message_contracts_reject_undeclared_fields() -> None:
    request = ChatTurnRequest(message="Hello ProfIno")
    assert request.message == "Hello ProfIno"
    with pytest.raises(ValidationError):
        ChatTurnRequest(message="hello", access_token="secret")
    with pytest.raises(ValidationError):
        ChatTurnRequest(message="   ")
    with pytest.raises(ValidationError):
        ChatTurnRequest(message="x" * 32_001)


def test_conversation_title_is_deterministic_normalized_bounded_and_safe() -> None:
    assert derive_conversation_title("  Résumé\n\t  du   projet  ") == "Résumé du projet"
    assert derive_conversation_title("\n\t") == "New conversation"
    assert len(derive_conversation_title("x" * 200)) == 80
    assert conversation_display_title(type("LegacyConversation", (), {"title": None})()) == "New conversation"


def test_conversation_creation_and_ownership_are_enforced() -> None:
    service = _service()
    first = _owner()
    result = service.execute(owner=first, request=ChatTurnRequest(message="First turn"), request_id="conversation-1")

    assert result.conversation_id
    assert result.request_id == "conversation-1"
    with pytest.raises(ConversationOwnershipDenied):
        service.execute(
            owner=_owner(),
            request=ChatTurnRequest(conversation_id=result.conversation_id, message="Cross-user"),
            request_id="conversation-2",
        )


def test_conversation_title_rename_is_owned_and_bounded() -> None:
    service = _service()
    first = _owner()
    result = service.execute(owner=first, request=ChatTurnRequest(message="Automatic title"), request_id="rename-create")

    renamed = service.rename_conversation(
        owner=first,
        conversation_id=result.conversation_id,
        title="  Custom\n  title  ",
        request_id="rename-1",
    )

    assert renamed.title == "Custom title"
    with pytest.raises(InvalidConversationTitle):
        service.rename_conversation(owner=first, conversation_id=result.conversation_id, title="x" * 81, request_id="rename-2")
    with pytest.raises(ConversationOwnershipDenied):
        service.rename_conversation(owner=_owner(), conversation_id=result.conversation_id, title="Other", request_id="rename-3")
    with pytest.raises(ConversationNotFound):
        service.execute(
            owner=first,
            request=ChatTurnRequest(conversation_id=uuid4(), message="Missing"),
            request_id="conversation-3",
        )


def test_anonymous_session_ownership_isolated() -> None:
    session_a = uuid4()
    session_b = uuid4()
    owner_a = _owner(session_a)
    owner_b = _owner(session_b)
    owner_b = owner_b.model_copy(update={"principal_id": owner_a.principal_id})
    service = _service()
    result = service.execute(owner=owner_a, request=ChatTurnRequest(message="A"), request_id="isolation-a")

    with pytest.raises(ConversationOwnershipDenied):
        service.execute(
            owner=owner_b,
            request=ChatTurnRequest(conversation_id=result.conversation_id, message="B"),
            request_id="isolation-b",
        )


def test_successful_turn_returns_safe_generation_metadata() -> None:
    service = _service()
    result = service.execute(owner=_owner(), request=ChatTurnRequest(message="Explain RAG"), request_id="safe-1")

    serialized = result.model_dump_json()
    assert result.assistant_content.startswith("Fake response:")
    assert result.generation.provider == "fake"
    assert "access_token" not in serialized
    assert "refresh_token" not in serialized
    assert "service_role_key" not in serialized
    assert "cookie" not in serialized.lower()


def test_quota_rejection_happens_before_generation() -> None:
    service = _service(token_limit=1)
    with pytest.raises(ChatGenerationFailed) as error:
        service.execute(owner=_owner(), request=ChatTurnRequest(message="quota"), request_id="quota-1")
    assert error.value.error_code == "LLM_QUOTA_EXCEEDED"
    assert error.value.status_code == 429
