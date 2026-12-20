# Conversation and message persistence

Task 19 adds the durable Supabase schema foundation for the existing provider-neutral conversation/chat-turn boundary. It creates `public.conversations` and `public.messages` only; the Python repository is intentionally not wired to these tables yet.

## Ownership

Both tables are owned by a Supabase Auth identity through `owner_id references auth.users(id)`. RLS uses `to authenticated` and `(select auth.uid()) = owner_id` for every user-facing policy. Anonymous Auth users are authenticated Postgres principals with their own UUID, so they may own temporary rows while remaining isolated from other anonymous and permanent users. There is no shared guest owner and no IP-based identity.

Messages also carry `owner_id`, and a composite foreign key `(conversation_id, owner_id)` references the parent conversation. A message cannot be inserted or updated with an owner different from its conversation.

## Retention and profiles

`conversations.expires_at` supports future cleanup of temporary anonymous data. The migration does not run cleanup automatically. Permanent profile behavior remains separate: Task 12 profile RLS continues to reject anonymous users, while conversation/message RLS permits anonymous Auth identities to own temporary conversation data.

## RLS policies

Authenticated users can select, insert, update, and delete only their own conversations. They can select and insert only their own messages. No public, anonymous, service-role, or `auth.uid() is null` policy is created. Message insertion additionally requires an owned parent conversation. The ownership indexes support the RLS predicates and the common owner/time and conversation/time access paths.

## Integrity and indexes

Status, role, message status, token counts, content size, title size, and JSON metadata shape have explicit checks. A conversation `updated_at` trigger sets timestamps on updates. Cascading foreign keys remove child conversations/messages when the Auth user is deleted.

Indexes cover conversations by owner and update time, messages by conversation and creation time, and messages by owner and creation time.

## Future integration

The future Supabase/PostgreSQL conversation and message repositories can implement the existing domain protocols without changing the chat-turn service or API contracts. Application input must derive owner ID from the verified request identity, never from client-supplied ownership fields. The hosted Supabase project is not modified by this task; verification is local-only.
