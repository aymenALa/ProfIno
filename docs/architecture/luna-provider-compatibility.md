# Luna provider compatibility

Phase 3 Task 27 verified the available Luna contract from the official Experiential Labs documentation. Luna is treated as a model/provider option, not as a ProfIno agent. Educational Professor remains the bounded Supervisor → Tutor → Verification workflow; a Luna gateway would only supply completions for those roles.

## Verified contract

- Endpoint: `POST /v1/chat/completions` on the official Experiential Labs API base.
- Authentication: backend-only `Authorization: Bearer` key.
- Model: a catalog slug, currently documented as `gpt-6-luna`.
- Request: OpenAI-compatible `model`, `messages`, and bounded `max_tokens`; ProfIno also sends one-attempt, no-fallback gateway controls.
- Response: OpenAI-compatible `choices[0].message.content`, `finish_reason`, and `usage` fields.
- Streaming: documented by the provider, but intentionally not used by this adapter.
- Failures: HTTP status and stable provider error codes are mapped to safe ProfIno categories; raw bodies are discarded.

## ProfIno boundaries

`LunaLLMGateway` is server-side and disabled unless `LLM_PROVIDER=luna`, `LLM_ENABLED=true`, `LUNA_ENDPOINT`, `LUNA_API_KEY`, and a model are explicitly configured. It uses the existing LLM quota reservation/finalization/release protocol and never silently falls back to Native, Groq, or fake generation.

The adapter does not perform model discovery, health checks, or live calls during capability discovery. Tests use an injected local HTTP transport only. Educational Professor remains responsible for prompt separation, evidence grounding, citation projection, and bounded role execution.

## Unresolved compatibility questions

- The exact account/model grant and pricing for a particular Luna key must be verified with `GET /v1/models` by an authorized operator before activation.
- Provider retention and organizational data-control settings must be reviewed for the intended ProfIno deployment before sending document-derived context.
- ProfIno does not use provider streaming, tool calls, web search, or provider citations for this adapter.

Official references:

- [Experiential Labs authentication](https://docs.experientiallabs.ai/docs/authentication)
- [Experiential Labs chat completions](https://docs.experientiallabs.ai/docs/chat-completions)
- [Experiential Labs model selection](https://docs.experientiallabs.ai/docs/model-selection)
- [Experiential Labs data controls](https://docs.experientiallabs.ai/docs/data-controls)
