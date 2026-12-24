from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_document_library_search_is_normalized_client_side_and_preserves_safe_scope() -> None:
    client_source = (ROOT / "apps" / "web" / "lib" / "document-client.ts").read_text(encoding="utf-8")
    workspace_source = (ROOT / "apps" / "web" / "components" / "document-workspace.tsx").read_text(encoding="utf-8")

    assert "normalizeDocumentSearchText" in client_source
    assert "documentMatchesSearch" in client_source
    assert '.normalize("NFKC")' in client_source
    assert ".toLocaleLowerCase()" in client_source
    assert "document-library-search" in workspace_source
    assert "Search document library" in workspace_source
    assert "document-status-filter" in workspace_source
    assert "Clear document search and filters" in workspace_source
    assert "No documents match your search." in workspace_source
    assert "filteredDocuments" in workspace_source
    assert "selectedDocumentIds.includes(item.id)" in workspace_source
    assert "owner_id" not in client_source
    assert "access_token" not in client_source
    assert "storage_path" not in client_source


def test_document_details_and_reindex_use_safe_existing_metadata_and_guard_duplicates() -> None:
    client_source = (ROOT / "apps" / "web" / "lib" / "document-client.ts").read_text(encoding="utf-8")
    workspace_source = (ROOT / "apps" / "web" / "components" / "document-workspace.tsx").read_text(encoding="utf-8")

    assert "document-details-select" in workspace_source
    assert 'aria-label="Document details"' in workspace_source
    assert "detailsDocument.original_filename" in workspace_source
    assert "detailsDocument.content_type" in workspace_source
    assert "detailsDocument.source_type" in workspace_source
    assert "detailsDocument.page_count" in workspace_source
    assert "detailsDocument.created_at" in workspace_source
    assert "detailsDocument.updated_at" in workspace_source
    assert "runIndexing" in workspace_source
    assert "indexDocument(documentId)" in workspace_source
    assert "indexingDocumentId !== null" in workspace_source
    assert "detailsDocument.status === \"ready\" || detailsDocument.status === \"failed\"" in workspace_source
    assert "setDetailsDocumentId(null)" in workspace_source
    assert "storage_path" not in workspace_source
    assert "owner_id" not in workspace_source
    assert "access_token" not in workspace_source
    assert "Authorization" not in workspace_source
    assert "indexDocument" in client_source
