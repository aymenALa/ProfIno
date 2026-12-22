from pathlib import Path


MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "supabase"
    / "migrations"
    / "20261222200000_document_storage_bucket_rls.sql"
)


def migration_sql() -> str:
    return MIGRATION.read_text(encoding="utf-8").lower()


def test_document_bucket_is_private_and_matches_application_upload_contract() -> None:
    sql = migration_sql()

    assert "insert into storage.buckets" in sql
    assert "'profino-local'" in sql
    assert "public" in sql
    assert "false" in sql
    assert "104857600" in sql
    for mime_type in (
        "application/pdf",
        "text/plain",
        "text/markdown",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ):
        assert mime_type in sql


def test_storage_policies_support_anonymous_auth_without_public_access() -> None:
    sql = migration_sql()

    for operation in ("insert", "select", "delete"):
        assert f"for {operation}" in sql
    assert sql.count("to authenticated") == 3
    assert "to anon" not in sql
    assert "to public" not in sql
    assert "is_anonymous" not in sql
    assert sql.count("(select auth.uid()::text)") == 3
    assert sql.count("(storage.foldername(name))[1] = 'documents'") == 3
    assert sql.count("(storage.foldername(name))[2]") == 3


def test_storage_policies_reject_malformed_and_traversal_paths() -> None:
    sql = migration_sql()

    assert sql.count("array_length(storage.foldername(name), 1) = 2") == 3
    assert sql.count("storage.filename(name) <> ''") == 3
    assert sql.count("name !~ '(^|/)\\.\\.(/|$)'") == 3
    assert "service_role" not in sql
    assert "grant all" not in sql
