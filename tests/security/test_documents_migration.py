from pathlib import Path


MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "supabase"
    / "migrations"
    / "20261220195344_documents_metadata_ownership.sql"
)


def migration_sql() -> str:
    return MIGRATION.read_text(encoding="utf-8").lower()


def test_documents_migration_has_metadata_schema_and_constraints() -> None:
    sql = migration_sql()

    assert "create table if not exists public.documents" in sql
    assert "id uuid primary key default gen_random_uuid()" in sql
    assert "owner_id uuid not null references auth.users(id) on delete cascade" in sql
    assert "conversation_id uuid references public.conversations(id) on delete set null" in sql
    for column in (
        "original_filename text not null",
        "storage_path text",
        "content_type text not null",
        "size_bytes bigint not null",
        "checksum_sha256 text",
        "status text not null default 'uploaded'",
        "source_type text not null default 'upload'",
        "page_count integer",
        "error_code text",
        "error_message text",
        "expires_at timestamptz",
        "created_at timestamptz not null default now()",
        "updated_at timestamptz not null default now()",
        "metadata jsonb not null default '{}'::jsonb",
    ):
        assert column in sql
    for constraint in (
        "documents_filename_check",
        "documents_content_type_check",
        "documents_size_check",
        "documents_checksum_sha256_check",
        "documents_status_check",
        "documents_source_type_check",
        "documents_page_count_check",
        "documents_error_code_check",
        "documents_error_message_check",
        "documents_metadata_object_check",
        "documents_storage_path_check",
    ):
        assert constraint in sql
    assert "size_bytes between 0 and 104857600" in sql
    assert "status in ('uploaded', 'processing', 'ready', 'failed', 'deleted')" in sql
    assert "source_type in ('upload', 'import')" in sql
    assert "storage_path !~ '(^|/)\\.\\.(/|$)'" in sql


def test_documents_migration_has_owner_rls_and_authenticated_grants() -> None:
    sql = migration_sql()

    assert "alter table public.documents enable row level security" in sql
    for policy in (
        "documents_select_own",
        "documents_insert_own",
        "documents_update_own",
        "documents_delete_own",
    ):
        assert f"create policy {policy}" in sql
    assert sql.count("to authenticated") == 5
    assert sql.count("(select auth.uid()) = owner_id") >= 4
    assert "with check ((select auth.uid()) = owner_id)" in sql
    assert "grant select, insert, update, delete" in sql
    assert "on table public.documents" in sql


def test_documents_migration_has_indexes_trigger_and_no_broad_access() -> None:
    sql = migration_sql()

    for index in (
        "documents_owner_created_at_idx",
        "documents_owner_status_idx",
        "documents_conversation_created_at_idx",
        "documents_checksum_sha256_idx",
    ):
        assert index in sql
    assert "documents_set_updated_at" in sql
    assert "create or replace function public.set_documents_updated_at()" in sql
    assert "to anon" not in sql
    assert "to public" not in sql
    assert "service_role" not in sql
    assert "auth.uid() is null" not in sql
    assert "grant all" not in sql
    assert "content text" not in sql
