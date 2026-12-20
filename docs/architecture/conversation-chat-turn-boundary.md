# Conversation and chat-turn boundary

ProfIno's conversation boundary is a provider-neutral application foundation for future chat, RAG, agent, and voice features. It currently uses deterministic in-memory repositories and the existing `LLMGateway`; it does not implement document retrieval, embeddings, citations, agents, voice, or a polished chat interface.

## Ownership and isolation

Every conversation and message carries a `ConversationOwner` containing the principal type, stable principal ID, and anonymous session ID when applicable. IP addresses are never used as ownership. A conversation lookup compares the complete owner tuple before any message or generation work proceeds, so a different user or anonymous session cannot access it.

Anonymous conversations are temporary process-local data for the demo boundary. Each anonymous session receives its own owner key. Data is never merged into another session or implicitly written to a permanent Supabase profile. A future durable repository can replace the in-memory adapters while retaining the same ownership contract.

## Message lifecycle

`POST /api/v1/conversations/turns` requires the existing request identity dependency and accepts only an optional conversation ID plus a bounded, non-empty message. The service creates or loads an owned active conversation, admits the request quota, calls the provider-neutral gateway, and persists the user and assistant messages only after successful generation.

The response contains conversation/message IDs, assistant content, safe generation metadata, token usage, finish reason, and request ID. It never contains cookies, access or refresh tokens, provider keys, authorization headers, stack traces, or filesystem paths.

## Quota and LLM integration

Request quota admission happens before generation. The existing `FakeLLMGateway` reserves estimated token budget, finalizes actual usage on success, and releases the reservation on provider failure. Provider errors are mapped to safe typed HTTP categories such as timeout, unavailable, malformed response, disabled provider, and quota exceeded. Prompt and generated content are not logged by the boundary.

## Failure cleanup

Ownership, validation, quota, and generation failures stop the turn before message persistence. The gateway owns token reservation cleanup, ensuring provider failure does not permanently consume reserved tokens. No provider fallback is performed.

## Future persistence and RAG insertion point

`ConversationRepository` and `MessageRepository` are protocols. A Supabase/PostgreSQL implementation may replace the in-memory adapters later without changing the service or route contracts. Future hybrid RAG can assemble bounded retrieved context before the gateway call; it must remain a separate runtime retrieval layer. Graphify is not part of runtime chat generation and is not a prompt-quota optimizer.

## Current limitations

The current repositories are process-local and unsuitable for multi-instance production. There is no conversation history retrieval endpoint, streaming, durable persistence, RAG, moderation, tool calling, or frontend chat UI yet.
