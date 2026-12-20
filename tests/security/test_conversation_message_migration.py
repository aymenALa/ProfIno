from pathlib import Path


MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "supabase"
    / "migrations"
    / "20261220141308_conversation_message_persistence.sql"
)


def migration_sql() -> str:
    return MIGRATION.read_text(encoding="utf-8").lower()


def test_conversation_message_migration_has_schema_and_integrity_rules() -> None:
    sql = migration_sql()

    assert "create table if not exists public.conversations" in sql
    assert "create table if not exists public.messages" in sql
    assert "owner_id uuid not null references auth.users(id) on delete cascade" in sql
    assert "expires_at timestamptz" in sql
    assert "metadata jsonb not null default '{}'::jsonb" in sql
    assert "conversations_status_check" in sql
    assert "messages_role_check" in sql
    assert "messages_status_check" in sql
    assert "messages_input_tokens_check" in sql
    assert "messages_output_tokens_check" in sql
    assert "messages_content_length_check" in sql
    assert "messages_conversation_owner_fkey" in sql
    assert "conversations_set_updated_at" in sql


def test_conversation_message_migration_has_rls_and_indexes() -> None:
    sql = migration_sql()

    assert "alter table public.conversations enable row level security" in sql
    assert "alter table public.messages enable row level security" in sql
    for policy in (
        "conversations_select_own",
        "conversations_insert_own",
        "conversations_update_own",
        "conversations_delete_own",
        "messages_select_own",
        "messages_insert_own",
    ):
        assert f"create policy {policy}" in sql
    assert sql.count("to authenticated") >= 6
    assert sql.count("(select auth.uid())") >= 6
    assert "conversations_owner_updated_at_idx" in sql
    assert "messages_conversation_created_at_idx" in sql
    assert "messages_owner_created_at_idx" in sql


def test_conversation_message_migration_has_no_broad_or_null_identity_access() -> None:
    sql = migration_sql()

    assert "to public" not in sql
    assert "to anon" not in sql
    assert "service_role" not in sql
    assert "auth.uid() is null" not in sql
    assert "grant all" not in sql
    assert "auth.uid()) = owner_id" in sql
