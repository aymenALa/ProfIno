from __future__ import annotations

from uuid import UUID

from packages.domain.educational_agents import AgentRequest, NativeEducationalAgentExecutor
from packages.domain.llm import FakeLLMGateway, LLMModelIdentifier
from packages.domain.quota import InMemoryQuotaRepository, QuotaPrincipal, QuotaService
from packages.domain.runtime import RuntimeCitationInput


PRINCIPAL = QuotaPrincipal(
    principal_type="anonymous",
    principal_id=UUID("11111111-1111-4111-8111-111111111111"),
    session_id=UUID("22222222-2222-4222-8222-222222222222"),
)


def _request(*, context: str = "The operating identifier is PROF-42.") -> AgentRequest:
    return AgentRequest(
        question="Explain the operating identifier.",
        controlled_context=context,
        citations=[
            RuntimeCitationInput(
                ordinal=0,
                page_number=1,
                section="Overview",
                source_format="text",
                document_filename="notes.txt",
                final_score=0.9,
            )
        ],
        complexity="complex",
    )


def test_native_executor_uses_three_bounded_gateway_roles_and_preserves_safe_citations() -> None:
    quota = QuotaService(InMemoryQuotaRepository(), request_limit_per_minute=20, token_limit_per_day=100_000)
    gateway = FakeLLMGateway(quota_service=quota)
    executor = NativeEducationalAgentExecutor(
        gateway,
        model=LLMModelIdentifier(provider="fake", model="deterministic-v1"),
        max_output_tokens=64,
    )

    result = executor.execute(_request(), quota_principal=PRINCIPAL, request_id="educational-success")

    assert result.error_category is None
    assert result.answer is not None
    assert result.agent_steps == 3
    assert result.provider is not None and result.provider.provider == "fake"
    assert len(result.citations) == 1
    assert result.usage is not None and result.usage.total_tokens > 0
    serialized = result.model_dump_json()
    assert "PROF-42" not in serialized
    assert "owner_id" not in serialized
    assert "storage_path" not in serialized


def test_native_executor_fails_closed_on_provider_timeout_without_fallback() -> None:
    gateway = FakeLLMGateway(failure="timeout")
    executor = NativeEducationalAgentExecutor(
        gateway,
        model=LLMModelIdentifier(provider="fake", model="deterministic-v1"),
    )

    result = executor.execute(_request(), quota_principal=PRINCIPAL, request_id="educational-timeout")

    assert result.answer is None
    assert result.error_category == "provider_timeout"
    assert result.citations == []


def test_native_executor_rejects_empty_controlled_context_without_gateway_work() -> None:
    gateway = FakeLLMGateway()
    executor = NativeEducationalAgentExecutor(
        gateway,
        model=LLMModelIdentifier(provider="fake", model="deterministic-v1"),
    )

    result = executor.execute(_request(context=""), quota_principal=PRINCIPAL, request_id="educational-empty")

    assert result.error_category == "verification_failed"
    assert result.citations == []
