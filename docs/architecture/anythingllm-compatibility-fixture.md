# AnythingLLM Compatibility Fixture

Phase 3 Task 10 pins the local test contract for the optional AnythingLLM runtime. The fixture is deterministic, test-only, and is never started by the application. It does not contact AnythingLLM, require credentials, store prompts, or contain document contents, owner IDs, tokens, or Storage paths.

Task 11 adds a separately versioned loopback-only mock server, `profino-anythingllm-compatible-mock/1.0.0`. It is used by one contract test through `127.0.0.1` and is disposed after the test. It is not an AnythingLLM binary and must not be described as hosted or production compatibility.

## Pinned compatibility shape

The adapter sends:

```text
POST /api/v1/workspace/{workspace_slug}/chat
Authorization: Bearer <backend-only API key>
Content-Type: application/json
```

The workspace slug comes from server configuration and is validated before the request. The request body is bounded and contains only:

```json
{
  "message": "<bounded user question>",
  "mode": "query",
  "sessionId": "<bounded ProfIno request correlation ID>"
}
```

The fixture records only method, path, workspace slug, body field names, message length, and whether an Authorization header exists. It never records the header value or body text.

## Successful response shape

The pinned fixture accepts this minimal response:

```json
{
  "type": "textResponse",
  "version": "1",
  "textResponse": "A bounded answer.",
  "sources": [
    { "filename": "Study Notes", "page": 1 }
  ]
}
```

`answer` and `response` are accepted as compatibility aliases for `textResponse`. If `type` or `version` is present, only `textResponse` and version `1` are accepted. The answer is capped at 32,000 characters and the whole response is capped at 1 MiB.

Provider source entries are untrusted hints. The adapter keeps a source only when its bounded filename and optional page match a citation already controlled by ProfIno. Provider source IDs, document IDs, paths, sections, owner metadata, and other fields are discarded. More than 20 source entries, malformed JSON, an unsupported version, or an absent answer fail safely.

## Error shapes

The fixture and adapter cover these HTTP categories without retaining response bodies:

- `401`/`403`: authentication failure;
- `429`: provider rate limit;
- other `4xx`: invalid request;
- `5xx`: provider/server failure;
- timeout or transport exception: bounded timeout/unavailable;
- invalid JSON, unsupported version/type, oversized body/source list, or missing answer: malformed response.

All errors are typed categories. Raw provider messages, response bodies, credentials, and headers are not returned or logged.

## Scope and default behavior

`RAG_RUNTIME=native` remains the default and continues to use the existing Groq/fake gateway. The fake transport is injected only by contract tests; the application does not auto-start it. Explicit AnythingLLM selection remains opt-in and never falls back to native or fake runtime after selection.
