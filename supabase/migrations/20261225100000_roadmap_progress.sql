-- Phase 3 Task 31: private learner progress for the shared ProfIno curriculum.
-- Local additive migration only; do not deploy without explicit authorization.

create table if not exists public.roadmap_progress (
  owner_id uuid not null references auth.users (id) on delete cascade,
  roadmap_id text not null,
  node_id text not null,
  status text not null default 'not_started',
  confidence_level text,
  private_note text,
  started_at timestamptz,
  completed_at timestamptz,
  updated_at timestamptz not null default now(),
  primary key (owner_id, roadmap_id, node_id),
  constraint roadmap_progress_status_check check (status in ('not_started', 'studying', 'completed', 'needs_review')),
  constraint roadmap_progress_confidence_check check (confidence_level is null or confidence_level in ('low', 'medium', 'high')),
  constraint roadmap_progress_note_length_check check (private_note is null or char_length(private_note) <= 500)
);

alter table public.roadmap_progress enable row level security;

drop policy if exists roadmap_progress_select_own on public.roadmap_progress;
create policy roadmap_progress_select_own on public.roadmap_progress
  for select to authenticated
  using ((select auth.uid()) = owner_id and coalesce((select auth.jwt() ->> 'is_anonymous'), 'false') <> 'true');

drop policy if exists roadmap_progress_insert_own on public.roadmap_progress;
create policy roadmap_progress_insert_own on public.roadmap_progress
  for insert to authenticated
  with check ((select auth.uid()) = owner_id and coalesce((select auth.jwt() ->> 'is_anonymous'), 'false') <> 'true');

drop policy if exists roadmap_progress_update_own on public.roadmap_progress;
create policy roadmap_progress_update_own on public.roadmap_progress
  for update to authenticated
  using ((select auth.uid()) = owner_id and coalesce((select auth.jwt() ->> 'is_anonymous'), 'false') <> 'true')
  with check ((select auth.uid()) = owner_id and coalesce((select auth.jwt() ->> 'is_anonymous'), 'false') <> 'true');

drop policy if exists roadmap_progress_delete_own on public.roadmap_progress;
create policy roadmap_progress_delete_own on public.roadmap_progress
  for delete to authenticated
  using ((select auth.uid()) = owner_id and coalesce((select auth.jwt() ->> 'is_anonymous'), 'false') <> 'true');
