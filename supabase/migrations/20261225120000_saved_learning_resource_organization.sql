-- Phase 3 Task 41: private saved-resource labels.
-- Local additive migration only; do not deploy without explicit authorization.

alter table public.saved_learning_resources
  add column if not exists private_label text;

alter table public.saved_learning_resources
  drop constraint if exists saved_learning_resources_label_length;

alter table public.saved_learning_resources
  add constraint saved_learning_resources_label_length
  check (private_label is null or char_length(private_label) <= 64);
