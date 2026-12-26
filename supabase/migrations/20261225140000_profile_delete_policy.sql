-- Phase 3 Task 44: allow an authenticated permanent caller to delete only its profile row.
-- Local additive migration only; do not deploy without separate authorization.

drop policy if exists profiles_delete_own on public.profiles;
create policy profiles_delete_own
  on public.profiles
  for delete
  to authenticated
  using (
    (select auth.uid()) = id
    and coalesce((select auth.jwt() ->> 'is_anonymous'), 'false') <> 'true'
  );
