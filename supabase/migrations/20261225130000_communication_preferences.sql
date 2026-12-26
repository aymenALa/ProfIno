-- Phase 3 Task 42: private opt-in communication consent.
-- Local additive migration only; do not deploy without separate authorization.

create table if not exists public.communication_preferences (
  owner_id uuid primary key references auth.users(id) on delete cascade,
  newsletter_opt_in boolean not null default false,
  learning_updates_opt_in boolean not null default false,
  product_updates_opt_in boolean not null default false,
  preferred_language text not null default 'en',
  update_frequency text not null default 'monthly',
  consent_updated_at timestamptz,
  updated_at timestamptz not null default now(),
  constraint communication_preferences_language_check check (char_length(preferred_language) between 2 and 32),
  constraint communication_preferences_frequency_check check (update_frequency in ('weekly', 'monthly'))
);

alter table public.communication_preferences enable row level security;
alter table public.communication_preferences force row level security;

drop policy if exists communication_preferences_select_own on public.communication_preferences;
create policy communication_preferences_select_own on public.communication_preferences for select to authenticated
  using ((select auth.uid()) = owner_id and coalesce((select auth.jwt() ->> 'is_anonymous'), 'false') <> 'true');
drop policy if exists communication_preferences_insert_own on public.communication_preferences;
create policy communication_preferences_insert_own on public.communication_preferences for insert to authenticated
  with check ((select auth.uid()) = owner_id and coalesce((select auth.jwt() ->> 'is_anonymous'), 'false') <> 'true');
drop policy if exists communication_preferences_update_own on public.communication_preferences;
create policy communication_preferences_update_own on public.communication_preferences for update to authenticated
  using ((select auth.uid()) = owner_id and coalesce((select auth.jwt() ->> 'is_anonymous'), 'false') <> 'true')
  with check ((select auth.uid()) = owner_id and coalesce((select auth.jwt() ->> 'is_anonymous'), 'false') <> 'true');
drop policy if exists communication_preferences_delete_own on public.communication_preferences;
create policy communication_preferences_delete_own on public.communication_preferences for delete to authenticated
  using ((select auth.uid()) = owner_id and coalesce((select auth.jwt() ->> 'is_anonymous'), 'false') <> 'true');
