# Conversation lifecycle

ProfIno conversations now support creation, history retrieval, and safe deletion through the provider-neutral application boundary.

## Creation and history

`POST /api/v1/conversations/turns` requires the existing request identity context. The service creates or loads only a conversation owned by that identity, applies request/token quota rules, calls the configured provider-neutral gateway, and persists the user and assistant messages through the selected repository.

`GET /api/v1/conversations/{conversation_id}` returns ordered messages and safe conversation metadata. Owner internals, tokens, cookies, provider keys, database errors, and stack traces are excluded.

`GET /api/v1/conversations?limit=20` returns up to 50 caller-owned, non-expired conversations in deterministic newest-first order. The response contains only IDs, lifecycle status, timestamps, expiration metadata, the applied limit, and request ID. No client-supplied owner identifier is accepted.

`PATCH /api/v1/conversations/{conversation_id}` accepts only a normalized custom `title` of up to 80 characters. It reuses the existing deployed `conversations.title` column, updates only an owned row, and returns safe conversation metadata. No migration or provider call is needed.

## Deletion and cascade

`DELETE /api/v1/conversations/{conversation_id}` requires the caller identity and deletes only an owned conversation. In memory mode, the conversation and its messages are removed together. In Supabase mode, the repository performs a caller-scoped conversation delete and relies on the database foreign-key cascade to remove `public.messages`.

Missing or cross-user conversations return the same safe not-found/ownership categories used by the existing boundary. No client-provided owner ID is accepted.

## Ownership and anonymous isolation

Memory conversations are isolated by the anonymous session identity. Supabase conversations are scoped to the verified Auth UUID and caller JWT, allowing RLS to enforce ownership. Anonymous Supabase users may own temporary conversations, but rows are never shared with another anonymous user or permanent user and are not merged into profiles. The frontend can switch only among conversations returned for the current caller; a missing, expired, or foreign conversation is removed from the local history view.

## Hosted smoke-test procedure

The controlled verification uses the existing hosted URL and public publishable key with:

```text
AUTH_BACKEND=supabase
PERSISTENCE_BACKEND=supabase
LLM_PROVIDER=fake
LLM_ENABLED=true
```

The procedure starts a temporary API process, creates one anonymous session and turn, reads history, checks isolation with a second session, deletes through the user-scoped API, verifies history is gone, stops the process, removes temporary logs, and checks that no temporary rows remain. It never uses the service-role key or hosted migration commands.

## Cleanup guarantees and limitations

The smoke test uses API-level deletion rather than privileged cleanup. If a verification step fails after a conversation is created, cleanup must retry the user-scoped DELETE before the process exits. Production retention cleanup for `expires_at`, streaming, and durable operational observability remain future work.
