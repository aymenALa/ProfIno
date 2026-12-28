from pathlib import Path


MIGRATION = Path("supabase/migrations/20261228100000_profiles_insert_grant.sql")


def test_profile_insert_grant_is_additive_and_authenticated_only() -> None:
    sql = MIGRATION.read_text(encoding="utf-8").strip()
    assert sql == "grant insert\non table public.profiles\nto authenticated;"
    assert "anon" not in sql
    assert "policy" not in sql
    assert "service_role" not in sql
