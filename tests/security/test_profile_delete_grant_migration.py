from pathlib import Path


MIGRATION = Path("supabase/migrations/20261226100000_profiles_delete_grant.sql")
POLICY_MIGRATION = Path("supabase/migrations/20261225140000_profile_delete_policy.sql")


def test_profile_delete_grant_is_additive_and_scoped_to_authenticated() -> None:
    sql = MIGRATION.read_text(encoding="utf-8").lower()
    assert sql == "grant delete\non table public.profiles\nto authenticated;\n"
    assert "service_role" not in sql
    assert "anon" not in sql


def test_existing_profile_delete_policy_remains_permanent_owner_scoped() -> None:
    sql = POLICY_MIGRATION.read_text(encoding="utf-8").lower()
    assert "for delete" in sql
    assert "to authenticated" in sql
    assert "(select auth.uid()) = id" in sql
    assert "coalesce((select auth.jwt() ->> 'is_anonymous'), 'false') <> 'true'" in sql
    assert "owner_id" not in sql
