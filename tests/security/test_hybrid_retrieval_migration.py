from pathlib import Path


MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "supabase"
    / "migrations"
    / "20261220220000_document_chunks_hybrid_search.sql"
)


def sql() -> str:
    return MIGRATION.read_text(encoding="utf-8").lower()


def test_hybrid_search_migration_has_fts_and_owner_scoped_vector_function() -> None:
    value = sql()
    assert "generated always as (to_tsvector('simple'::regconfig, content)) stored" in value
    assert "using gin (search_vector)" in value
    assert "create or replace function public.search_document_chunks_keyword" in value
    assert "create or replace function public.match_document_chunks" in value
    assert "chunks.owner_id = match_owner_id" in value
    assert "chunks.embedding <=> query_embedding" in value
    assert "join public.documents as documents" in value
    assert "to authenticated" in value


def test_hybrid_search_functions_do_not_grant_public_or_anonymous_access() -> None:
    value = sql()
    assert "revoke all on function public.search_document_chunks_keyword" in value
    assert "revoke all on function public.match_document_chunks" in value
    assert "from anon" in value
    assert "from public" in value
    assert "service_role" not in value
