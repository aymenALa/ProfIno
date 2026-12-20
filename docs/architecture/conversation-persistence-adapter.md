# Conversation persistence adapter

Phase 2 Task 1 connects the existing conversation/chat-turn boundary to an explicit persistence backend while preserving the provider-neutral repository protocols.

## Backend selection

`PERSISTENCE_BACKEND=memory` is the safe local/test default. It selects deterministic process-local repositories. `PERSISTENCE_BACKEND=supabase` requires `AUTH_BACKEND=supabase`, `SUPABASE_URL`, and the public `SUPABASE_ANON_KEY`; invalid configuration fails closed. Selection occurs in `create_conversation_repositories`. A Supabase failure never falls back to memory.

## Caller token and RLS

The request identity dependency validates the caller and keeps the access token in request-internal state. The repository receives that token only as an internal argument and uses it in the Supabase client’s `Authorization` header. The token is never placed in a domain model, serialized response, log, exception message, or client input. The Supabase client uses only the publishable/anonymous key; the service-role key is forbidden.

Because the caller JWT is sent to PostgREST, the database evaluates `auth.uid()` and the conversation/message RLS policies from Task 19. Repository queries also scope by the verified principal ID. Client input cannot provide an owner ID.

## PostgreSQL grants and RLS

RLS policies define which rows a caller may access, but PostgreSQL table privileges are also required before PostgREST can evaluate those policies. Migration `20261220194338_conversation_authenticated_table_grants.sql` grants only the required privileges to the `authenticated` role:

- `USAGE` on schema `public`;
- `SELECT, UPDATE` on `public.profiles`;
- `SELECT, INSERT, UPDATE, DELETE` on `public.conversations`;
- `SELECT, INSERT` on `public.messages`.

The migration contains no grants to `anon`, no service-role privileges, and no changes to RLS policies. Anonymous access remains restricted by the existing `TO authenticated` ownership policies and `auth.uid()` checks. Local Supabase may expose baseline role privileges inherited from its default `public` ACL; those are not grants made by this migration, and RLS remains the data-access boundary.

The hosted correction was verified by checking the effective `authenticated` privileges, RLS flags, and policy metadata without reading application rows. User-scoped persistence must never use the service-role key.

## Ownership and history

`ChatTurnService` remains responsible for application ownership checks and delegates persistence to the selected repository. `POST /api/v1/conversations/turns` works with both memory and Supabase adapters. `GET /api/v1/conversations/{conversation_id}` returns only safe conversation metadata and ordered messages; internal owner objects are omitted from the public response.

Anonymous Supabase Auth identities can persist temporary conversations under their own Auth UUID. They are never merged into another identity or a permanent profile. Memory-mode anonymous conversations remain process-local and isolated by session.

## Failure behavior

Persistence timeout, unavailable, invalid configuration, missing conversation, ownership, and message persistence failures map to stable safe categories. Raw PostgREST, PostgreSQL, SDK, token, cookie, and authorization-header values are not returned. A Supabase failure is not converted into a successful memory operation.

## Local verification

The local Docker database can be rebuilt with:

```text
npx supabase db reset --no-seed
npx supabase migration list
```

These commands target the local stack by default. No `--remote`, `db push`, or hosted project command is part of this workflow. Local metadata and rollback-only RLS checks verify tables, policies, indexes, constraints, ownership isolation, and cleanup.

## Future work

Pagination, retention cleanup for `expires_at`, transactional message batches, and production repository observability remain future work. The adapter is ready for those extensions without changing the chat-turn contract. Service-role credentials must never be introduced for user-scoped persistence.
