-- Phase 3 Task 40: caller-owned normalized learning resources.
-- Local additive migration only; do not deploy without explicit authorization.

create table if not exists public.saved_learning_resources (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users (id) on delete cascade,
  title text not null,
  provider text not null,
  canonical_url text not null,
  resource_type text not null,
  subject text,
  level text,
  language text not null default 'en',
  instructor_or_author text,
  description text not null,
  free_access_evidence jsonb not null,
  verification_status text not null,
  source_attribution text not null,
  embed_eligibility text not null default 'unknown',
  embed_url text,
  roadmap_node_id text,
  private_note text,
  saved_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint saved_learning_resources_owner_url_unique unique (owner_id, canonical_url),
  constraint saved_learning_resources_title_length check (char_length(title) between 1 and 240),
  constraint saved_learning_resources_description_length check (char_length(description) between 1 and 500),
  constraint saved_learning_resources_note_length check (private_note is null or char_length(private_note) <= 500),
  constraint saved_learning_resources_verification_check check (verification_status in ('verified', 'partially_verified')),
  constraint saved_learning_resources_type_check check (resource_type in ('course', 'documentation', 'lecture', 'tutorial', 'video', 'exercise', 'book', 'other')),
  constraint saved_learning_resources_embed_check check (embed_eligibility in ('allowed', 'not_allowed', 'unknown'))
);

alter table public.saved_learning_resources enable row level security;

drop policy if exists saved_learning_resources_select_own on public.saved_learning_resources;
create policy saved_learning_resources_select_own on public.saved_learning_resources
  for select to authenticated
  using ((select auth.uid()) = owner_id and coalesce((select auth.jwt() ->> 'is_anonymous'), 'false') <> 'true');

drop policy if exists saved_learning_resources_insert_own on public.saved_learning_resources;
create policy saved_learning_resources_insert_own on public.saved_learning_resources
  for insert to authenticated
  with check ((select auth.uid()) = owner_id and coalesce((select auth.jwt() ->> 'is_anonymous'), 'false') <> 'true');

drop policy if exists saved_learning_resources_update_own on public.saved_learning_resources;
create policy saved_learning_resources_update_own on public.saved_learning_resources
  for update to authenticated
  using ((select auth.uid()) = owner_id and coalesce((select auth.jwt() ->> 'is_anonymous'), 'false') <> 'true')
  with check ((select auth.uid()) = owner_id and coalesce((select auth.jwt() ->> 'is_anonymous'), 'false') <> 'true');

drop policy if exists saved_learning_resources_delete_own on public.saved_learning_resources;
create policy saved_learning_resources_delete_own on public.saved_learning_resources
  for delete to authenticated
  using ((select auth.uid()) = owner_id and coalesce((select auth.jwt() ->> 'is_anonymous'), 'false') <> 'true');
