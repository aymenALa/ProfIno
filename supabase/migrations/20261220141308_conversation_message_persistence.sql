-- ProfIno durable conversation and message persistence foundation.
-- Rows are owned by Supabase Auth identities, including temporary anonymous users.
-- Retention cleanup can later remove rows whose expires_at has passed.

create table if not exists public.conversations (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  title text,
  status text not null default 'active',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  expires_at timestamptz,
  metadata jsonb not null default '{}'::jsonb,
  constraint conversations_status_check
    check (status in ('active', 'archived')),
  constraint conversations_title_length_check
    check (title is null or char_length(title) <= 200),
  constraint conversations_metadata_object_check
    check (jsonb_typeof(metadata) = 'object'),
  constraint conversations_id_owner_key unique (id, owner_id)
);

comment on table public.conversations is
  'User-owned conversations. Anonymous Auth users may own temporary rows; expires_at supports future cleanup.';
comment on column public.conversations.owner_id is
  'Supabase Auth user ID from auth.uid(); never an IP address or an application-supplied ownership authority.';
comment on column public.conversations.expires_at is
  'Optional retention deadline for temporary anonymous conversations and future cleanup jobs.';

create table if not exists public.messages (
  id uuid primary key default gen_random_uuid(),
  conversation_id uuid not null,
  owner_id uuid not null references auth.users(id) on delete cascade,
  role text not null,
  content text not null,
  status text not null default 'completed',
  input_tokens integer,
  output_tokens integer,
  created_at timestamptz not null default now(),
  metadata jsonb not null default '{}'::jsonb,
  constraint messages_conversation_owner_fkey
    foreign key (conversation_id, owner_id)
    references public.conversations(id, owner_id)
    on delete cascade,
  constraint messages_role_check
    check (role in ('system', 'user', 'assistant', 'tool')),
  constraint messages_status_check
    check (status in ('pending', 'completed', 'failed')),
  constraint messages_input_tokens_check
    check (input_tokens is null or input_tokens >= 0),
  constraint messages_output_tokens_check
    check (output_tokens is null or output_tokens >= 0),
  constraint messages_content_length_check
    check (char_length(content) between 1 and 1000000 and octet_length(content) <= 4000000),
  constraint messages_metadata_object_check
    check (jsonb_typeof(metadata) = 'object')
);

comment on table public.messages is
  'Conversation messages owned by the same Supabase Auth identity as their parent conversation.';
comment on column public.messages.owner_id is
  'Must match conversations.owner_id through the composite foreign key; it is not trusted from client ownership input.';

create index if not exists conversations_owner_updated_at_idx
  on public.conversations (owner_id, updated_at desc);

create index if not exists messages_conversation_created_at_idx
  on public.messages (conversation_id, created_at asc);

create index if not exists messages_owner_created_at_idx
  on public.messages (owner_id, created_at desc);

create or replace function public.set_conversations_updated_at()
returns trigger
language plpgsql
set search_path = public
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

drop trigger if exists conversations_set_updated_at on public.conversations;
create trigger conversations_set_updated_at
  before update on public.conversations
  for each row execute function public.set_conversations_updated_at();

alter table public.conversations enable row level security;
alter table public.messages enable row level security;

drop policy if exists conversations_select_own on public.conversations;
create policy conversations_select_own
  on public.conversations
  for select
  to authenticated
  using ((select auth.uid()) = owner_id);

drop policy if exists conversations_insert_own on public.conversations;
create policy conversations_insert_own
  on public.conversations
  for insert
  to authenticated
  with check ((select auth.uid()) = owner_id);

drop policy if exists conversations_update_own on public.conversations;
create policy conversations_update_own
  on public.conversations
  for update
  to authenticated
  using ((select auth.uid()) = owner_id)
  with check ((select auth.uid()) = owner_id);

drop policy if exists conversations_delete_own on public.conversations;
create policy conversations_delete_own
  on public.conversations
  for delete
  to authenticated
  using ((select auth.uid()) = owner_id);

drop policy if exists messages_select_own on public.messages;
create policy messages_select_own
  on public.messages
  for select
  to authenticated
  using ((select auth.uid()) = owner_id);

drop policy if exists messages_insert_own on public.messages;
create policy messages_insert_own
  on public.messages
  for insert
  to authenticated
  with check (
    (select auth.uid()) = owner_id
    and exists (
      select 1
      from public.conversations as c
      where c.id = conversation_id
        and c.owner_id = (select auth.uid())
    )
  );
