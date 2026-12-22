from pathlib import Path


MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "supabase"
    / "migrations"
    / "20261220210000_document_chunks_pgvector.sql"
)


def migration_sql() -> str:
    return MIGRATION.read_text(encoding="utf-8").lower()


def test_document_chunks_migration_has_pgvector_schema_and_constraints() -> None:
    sql = migration_sql()

    assert "create extension if not exists vector with schema extensions" in sql
    assert "create table if not exists public.document_chunks" in sql
    for column in (
        "id uuid primary key default gen_random_uuid()",
        "document_id uuid not null",
        "owner_id uuid not null references auth.users(id) on delete cascade",
        "chunk_key text not null",
        "ordinal integer not null",
        "content text not null",
        "content_hash text not null",
        "page_number integer",
        "section_heading text",
        "start_offset integer",
        "end_offset integer",
        "source_format text",
        "embedding_model text",
        "embedding_dimension integer",
        "embedding extensions.vector(32)",
        "metadata jsonb not null default '{}'::jsonb",
        "created_at timestamptz not null default now()",
        "updated_at timestamptz not null default now()",
    ):
        assert column in sql
    for constraint in (
        "document_chunks_document_owner_fkey",
        "document_chunks_ordinal_check",
        "document_chunks_content_check",
        "document_chunks_hash_check",
        "document_chunks_offsets_check",
        "document_chunks_metadata_object_check",
        "document_chunks_embedding_consistency_check",
        "document_chunks_document_ordinal_key unique",
        "document_chunks_document_hash_key unique",
    ):
        assert constraint in sql
    assert "char_length(content) between 1 and 4000" in sql
    assert "content_hash ~ '^[0-9a-f]{64}$'" in sql


def test_document_chunks_migration_has_owner_rls_grants_and_no_broad_access() -> None:
    sql = migration_sql()

    assert "alter table public.document_chunks enable row level security" in sql
    for policy in (
        "document_chunks_select_own",
        "document_chunks_insert_own",
        "document_chunks_update_own",
        "document_chunks_delete_own",
    ):
        assert f"create policy {policy}" in sql
    assert "(select auth.uid()) = owner_id" in sql
    assert "grant select, insert, update, delete" in sql
    assert "on table public.document_chunks" in sql
    assert "to anon" not in sql
    assert "to public" not in sql
    assert "revoke all on table public.document_chunks from anon" in sql
    assert "revoke all on table public.document_chunks from public" in sql
    assert "service_role" not in sql
    assert "auth.uid() is null" not in sql


def test_document_chunks_migration_has_indexes_and_updated_at_trigger() -> None:
    sql = migration_sql()

    for index in (
        "document_chunks_owner_document_ordinal_idx",
        "document_chunks_content_hash_idx",
        "document_chunks_source_page_idx",
        "document_chunks_embedding_cosine_idx",
        "using hnsw (embedding extensions.vector_cosine_ops)",
    ):
        assert index in sql
    assert "create or replace function public.set_document_chunks_updated_at()" in sql
    assert "document_chunks_set_updated_at" in sql
