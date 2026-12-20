# Provider-neutral LLM gateway

ProfIno uses an application-owned `LLMGateway` protocol so future chat, RAG, agent, and voice orchestration depends on stable contracts rather than a vendor SDK. This task adds the boundary only; it does not add an AI endpoint or call a real provider.

## Contracts

`LLMCompletionRequest` contains a provider/model identifier, non-empty typed messages, and bounded generation parameters. `LLMCompletionResponse` contains generated content, a finish reason, safe provider metadata, and exact prompt/completion/total token usage. Extra fields are rejected, and no contract accepts credentials, cookies, or authorization headers.

Provider failures use safe categories such as disabled, invalid request, timeout, unavailable, rate limited, quota exceeded, unsupported model, and malformed response. They expose retryability and a stable error code, never raw provider exceptions.

## Deterministic fake gateway

`FakeLLMGateway` is the current adapter for tests and local orchestration. It makes no network calls, needs no credentials, returns deterministic content and usage, and can simulate latency, timeout, unavailable, invalid-request, rate-limit, or malformed-response failures. A disabled gateway fails closed; there is no silent provider fallback.

## Token quota semantics

When a quota service is supplied, generation first reserves an estimate of input plus maximum output tokens. Success finalizes the reservation with actual usage. Provider failure releases the reservation, so a failed provider call does not permanently consume quota. Quota failures map to the safe `LLM_QUOTA_EXCEEDED` category. This boundary is not exposed through an end-user chat route yet.

## Configuration and secrets

Provider selection, model, enabled state, request timeout, and input/output limits are typed settings. Local and test defaults keep the provider disabled. Enabling a real provider requires a backend-only `SecretStr` key in production; no provider key is present in frontend configuration, logs, errors, serialized responses, or tests. Prompt contents are not logged by the gateway.

## Future adapters

A real provider adapter may implement `LLMGateway` behind the same contracts and use the configured timeout and limits. It must use an explicit transport timeout, translate SDK errors into the safe categories, and preserve quota finalization/release semantics. Provider SDK types must not leak into domain or route code.

Graphify remains a development-time codebase graph for scoped source understanding, relationship discovery, and explainability. It is not an LLM prompt-quota optimizer. Runtime token reduction belongs to future hybrid RAG retrieval limits, reranking, summaries, context budgets, and caching.
