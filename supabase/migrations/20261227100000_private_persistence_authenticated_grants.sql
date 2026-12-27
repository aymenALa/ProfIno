-- Phase 3 Task 57: grant authenticated callers access to their private tables.
-- RLS policies remain authoritative for ownership and anonymous denial.

grant select, insert, update, delete on table public.communication_preferences to authenticated;
grant select, insert, update, delete on table public.roadmap_progress to authenticated;
grant select, insert, update, delete on table public.saved_learning_resources to authenticated;
