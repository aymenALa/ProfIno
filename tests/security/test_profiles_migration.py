from pathlib import Path


MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "supabase"
    / "migrations"
    / "20261220120000_create_profiles.sql"
)


def migration_sql() -> str:
    return MIGRATION.read_text(encoding="utf-8").lower()


def test_profiles_migration_has_required_schema_and_rls() -> None:
    sql = migration_sql()

    assert "create table if not exists public.profiles" in sql
    assert "id uuid primary key references auth.users (id) on delete cascade" in sql
    assert "display_name text" in sql
    assert "avatar_url text" in sql
    assert "created_at timestamptz not null default now()" in sql
    assert "updated_at timestamptz not null default now()" in sql
    assert "alter table public.profiles enable row level security" in sql
    assert "to authenticated" in sql
    assert "using (" in sql
    assert "(select auth.uid()) = id" in sql
    assert "auth.jwt() ->> 'is_anonymous'" in sql
    assert "with check (" in sql


def test_profile_creation_and_update_triggers_are_restricted() -> None:
    sql = migration_sql()

    assert "security definer" in sql
    assert "set search_path = public" in sql
    assert "on conflict (id) do nothing" in sql
    assert "on_auth_user_created_profile" in sql
    assert "profiles_set_updated_at" in sql
    assert "profiles_prevent_id_change" in sql
    assert "profile id is immutable" in sql
    assert "revoke all on function public.handle_new_user_profile() from public" in sql


def test_profiles_migration_has_no_broad_or_service_role_access() -> None:
    sql = migration_sql()

    assert "\n  to public\n" not in sql
    assert "\n  to anon\n" not in sql
    assert "service_role" not in sql
    assert "grant all" not in sql
    assert "insert policy" not in sql
    assert "delete policy" not in sql
