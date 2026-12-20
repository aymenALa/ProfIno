# Supabase profile persistence

Task 12 adds the first durable application table under `public.profiles`. The
table is intentionally small and is linked one-to-one with `auth.users`:

- `id` is the Auth user UUID and is the primary key;
- `display_name` and `avatar_url` are optional profile metadata;
- `created_at` and `updated_at` are server-maintained timestamps.

## Creation and updates

An `after insert` trigger on `auth.users` calls a `security definer` function
with `search_path = public`. It copies only optional display-name and avatar
metadata, performs no logging, and uses `on conflict do nothing` so a repeated
profile creation cannot duplicate a row. The function is not executable by the
public role. A separate `before update` trigger maintains `updated_at`, and a
guard trigger rejects changes to the profile `id`.

## Row-level security

RLS is enabled on `public.profiles` with only two policies:

- non-anonymous authenticated users may select their own row;
- non-anonymous authenticated users may update their own row, with the new row
  still required to have their own `auth.uid()`.

Anonymous Auth users also receive the `authenticated` Postgres role, so both
policies explicitly reject a JWT whose verified `is_anonymous` claim is `true`.
There is deliberately no public policy and no insert or delete policy. Profile
creation is owned by the Auth trigger. The service role is not used by these
policies and remains outside browser code.

## Local verification

The migration is applied only to the local Supabase Docker stack during local
development. From the repository root, inspect the local stack and apply the
tracked migrations with:

```powershell
npx supabase status
npx supabase db reset
```

These commands are local-only when the project is not linked. They are not a
substitute for a hosted deployment operation; hosted migration rollout remains
a separately approved action. Do not run `supabase db push` for this task.

The deterministic security tests in `tests/security/test_profiles_migration.py`
verify the migration's schema, trigger, RLS, and absence of broad/service-role
policies without contacting Supabase. A future database test harness should
exercise JWT-backed RLS as an authenticated user against a disposable local
database. The current repository has no such harness, so this task does not
claim end-to-end hosted or JWT policy behavior.
