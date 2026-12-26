-- Phase 3 Task 29: bounded learner preferences for authenticated callers.
-- This additive migration does not alter existing ownership or anonymous policy rules.

alter table public.profiles
  add column if not exists usage_type text not null default 'personal',
  add column if not exists role text not null default 'student',
  add column if not exists study_field text not null default 'other',
  add column if not exists current_level text not null default 'unknown',
  add column if not exists subjects text[] not null default '{}',
  add column if not exists learning_goals text[] not null default '{}',
  add column if not exists preferred_language text not null default 'en',
  add column if not exists explanation_style text not null default 'clear',
  add column if not exists available_study_time_minutes integer,
  add column if not exists learning_preferences text[] not null default '{}',
  add column if not exists onboarding_completed boolean not null default false;

alter table public.profiles
  drop constraint if exists profiles_usage_type_check,
  drop constraint if exists profiles_role_check,
  drop constraint if exists profiles_study_field_check,
  drop constraint if exists profiles_current_level_check,
  drop constraint if exists profiles_explanation_style_check,
  drop constraint if exists profiles_study_time_check,
  drop constraint if exists profiles_subjects_count_check,
  drop constraint if exists profiles_learning_goals_count_check,
  drop constraint if exists profiles_learning_preferences_count_check;

alter table public.profiles
  add constraint profiles_usage_type_check check (usage_type in ('personal', 'team')),
  add constraint profiles_role_check check (role in ('student', 'developer', 'researcher', 'teacher', 'other')),
  add constraint profiles_study_field_check check (study_field in ('development', 'data', 'ai', 'cybersecurity', 'web', 'backend', 'other')),
  add constraint profiles_current_level_check check (current_level in ('beginner', 'intermediate', 'advanced', 'unknown')),
  add constraint profiles_explanation_style_check check (explanation_style in ('clear', 'conversational', 'technical', 'socratic', 'concise')),
  add constraint profiles_study_time_check check (available_study_time_minutes is null or available_study_time_minutes between 0 and 1440),
  add constraint profiles_subjects_count_check check (cardinality(subjects) <= 10),
  add constraint profiles_learning_goals_count_check check (cardinality(learning_goals) <= 5),
  add constraint profiles_learning_preferences_count_check check (cardinality(learning_preferences) <= 8);

drop policy if exists profiles_insert_own on public.profiles;
create policy profiles_insert_own
  on public.profiles
  for insert
  to authenticated
  with check (
    (select auth.uid()) = id
    and coalesce((select auth.jwt() ->> 'is_anonymous'), 'false') <> 'true'
  );
