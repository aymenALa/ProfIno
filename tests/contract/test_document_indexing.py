from __future__ import annotations

from io import BytesIO
from uuid import UUID

import pytest

from packages.db.document_chunk_repository import InMemoryDocumentChunkRepository
from packages.domain.chunking import DocumentChunkingService
from packages.domain.document import (
    DocumentOwner,
    DocumentProviderUnavailable,
    DocumentService,
    DocumentStatus,
    InMemoryDocumentRepository,
    InMemoryObjectStorage,
)
from packages.domain.embedding import FakeEmbeddingGateway
from packages.domain.extraction import (
    DocumentExtractionService,
    ExtractionRequest,
    MalformedDocumentError,
)
from packages.domain.indexing import (
    DocumentIndexingService,
    IndexingDocumentNotFound,
    IndexingEmbeddingTimeout,
    IndexingRequest,
)
from packages.extraction.parsers import (
    DOCXDocumentExtractor,
    MarkdownDocumentExtractor,
    PDFDocumentExtractor,
    TextDocumentExtractor,
)


OWNER = DocumentOwner(
    principal_type="anonymous",
    principal_id=UUID("44444444-4444-4444-8444-444444444444"),
    session_id=UUID("55555555-5555-4555-8555-555555555555"),
)
OTHER_OWNER = DocumentOwner(
    principal_type="anonymous",
    principal_id=UUID("66666666-6666-4666-8666-666666666666"),
    session_id=UUID("77777777-7777-4777-8777-777777777777"),
)


def extraction_service() -> DocumentExtractionService:
    return DocumentExtractionService(
        {
            "pdf": PDFDocumentExtractor(),
            "text": TextDocumentExtractor(),
            "markdown": MarkdownDocumentExtractor(),
            "docx": DOCXDocumentExtractor(),
        }
    )


def indexing_fixture(*, gateway=None, chunks=None):
    documents = InMemoryDocumentRepository()
    storage = InMemoryObjectStorage()
    document_service = DocumentService(documents, storage)
    chunk_repository = chunks or InMemoryDocumentChunkRepository(embedding_dimension=32)
    service = DocumentIndexingService(
        documents,
        storage,
        extraction_service(),
        DocumentChunkingService(chunk_size=64, overlap=8, max_chunks=100),
        gateway or FakeEmbeddingGateway(dimension=32, max_batch_size=2),
        chunk_repository,
        embedding_provider="fake",
        embedding_model="deterministic-v1",
        embedding_dimension=32,
        embedding_max_input_chars=100_000,
        embedding_max_batch_size=2,
        max_input_bytes=100 * 1024 * 1024,
        max_output_chars=5_000_000,
    )
    return document_service, documents, storage, chunk_repository, service


def test_text_and_markdown_indexing_preserves_order_provenance_and_status() -> None:
    document_service, documents, _, chunks, service = indexing_fixture()
    text_document = document_service.upload(
        owner=OWNER,
        filename="notes.txt",
        content_type="text/plain",
        content=b"first paragraph\n\nsecond paragraph with enough content",
        request_id="index-text",
    )
    markdown_document = document_service.upload(
        owner=OWNER,
        filename="notes.md",
        content_type="text/markdown",
        content=b"# Heading\n\nMarkdown body",
        request_id="index-markdown",
    )

    result = service.index(IndexingRequest(document_id=text_document.id, request_id="index-text"), owner=OWNER)
    markdown_result = service.index(
        IndexingRequest(document_id=markdown_document.id, request_id="index-markdown"), owner=OWNER
    )

    assert result.status == "ready"
    assert result.chunk_count == result.embedded_count
    assert markdown_result.status == "ready"
    assert documents.get(text_document.id, owner=OWNER).status is DocumentStatus.READY
    stored = chunks.list_for_document(text_document.id, owner=OWNER)
    assert [item.chunk.metadata.ordinal for item in stored] == list(range(len(stored)))
    assert all(item.chunk.metadata.document_id == text_document.id for item in stored)
    assert all(item.embedding is not None and item.embedding.dimension == 32 for item in stored)


def test_pdf_and_docx_indexing_use_the_existing_extraction_boundary() -> None:
    from docx import Document
    from pypdf import PdfWriter

    pdf_writer = PdfWriter()
    page = pdf_writer.add_blank_page(width=612, height=792)
    from pypdf.generic import DictionaryObject, NameObject, NumberObject, StreamObject

    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    stream = StreamObject()
    stream._data = b"BT /F1 12 Tf 72 720 Td (PDF indexing content) Tj ET"
    stream[NameObject("/Length")] = NumberObject(len(stream._data))
    page[NameObject("/Contents")] = stream
    output = BytesIO()
    pdf_writer.write(output)

    docx_output = BytesIO()
    docx = Document()
    docx.add_paragraph("DOCX indexing content")
    docx.save(docx_output)

    for filename, content_type, content in (
        ("file.pdf", "application/pdf", output.getvalue()),
        (
            "file.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            docx_output.getvalue(),
        ),
    ):
        document_service, _, _, chunks, service = indexing_fixture()
        document = document_service.upload(
            owner=OWNER,
            filename=filename,
            content_type=content_type,
            content=content,
            request_id="index-binary",
        )
        result = service.index(IndexingRequest(document_id=document.id, request_id="index-binary"), owner=OWNER)
        assert result.status == "ready"
        assert chunks.list_for_document(document.id, owner=OWNER)


def test_reindexing_is_idempotent_and_does_not_duplicate_chunks() -> None:
    document_service, _, _, chunks, service = indexing_fixture()
    document = document_service.upload(
        owner=OWNER,
        filename="repeat.txt",
        content_type="text/plain",
        content=b"repeatable content for deterministic indexing",
        request_id="repeat",
    )
    request = IndexingRequest(document_id=document.id, request_id="repeat")
    first = service.index(request, owner=OWNER)
    second = service.index(request, owner=OWNER)

    assert first.chunk_count == second.chunk_count
    assert len(chunks.list_for_document(document.id, owner=OWNER)) == first.chunk_count


def test_ownership_missing_document_and_provider_failures_are_safe() -> None:
    document_service, documents, storage, chunks, service = indexing_fixture()
    document = document_service.upload(
        owner=OWNER,
        filename="private.txt",
        content_type="text/plain",
        content=b"private content",
        request_id="private",
    )

    with pytest.raises(IndexingDocumentNotFound):
        service.index(IndexingRequest(document_id=document.id, request_id="cross"), owner=OTHER_OWNER)
    with pytest.raises(IndexingDocumentNotFound):
        service.index(IndexingRequest(document_id=UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"), request_id="missing"), owner=OWNER)

    service._embeddings = FakeEmbeddingGateway(dimension=32, failure="timeout")
    with pytest.raises(IndexingEmbeddingTimeout):
        service.index(IndexingRequest(document_id=document.id, request_id="timeout"), owner=OWNER)
    assert documents.get(document.id, owner=OWNER).status is DocumentStatus.FAILED
    assert chunks.list_for_document(document.id, owner=OWNER) == []
    class FailingStorage(InMemoryObjectStorage):
        def get(self, path, *, owner, access_token=None):
            raise DocumentProviderUnavailable("private storage details")

    service._storage = FailingStorage()
    with pytest.raises(Exception) as error:
        service.index(IndexingRequest(document_id=document.id, request_id="storage"), owner=OWNER)
    assert "private" not in str(error.value)


def test_extraction_failure_cleans_up_and_marks_failed() -> None:
    document_service, documents, storage, chunks, _ = indexing_fixture()

    class FailingExtractor:
        def extract(self, request: ExtractionRequest):
            raise MalformedDocumentError("private parser detail")

    document = document_service.upload(
        owner=OWNER,
        filename="bad.txt",
        content_type="text/plain",
        content=b"bad",
        request_id="bad",
    )
    service = DocumentIndexingService(
        documents,
        storage,
        FailingExtractor(),
        DocumentChunkingService(),
        FakeEmbeddingGateway(dimension=32),
        chunks,
        embedding_provider="fake",
        embedding_model="deterministic-v1",
        embedding_dimension=32,
        embedding_max_input_chars=100_000,
        embedding_max_batch_size=32,
        max_input_bytes=100 * 1024 * 1024,
        max_output_chars=5_000_000,
    )
    with pytest.raises(Exception) as error:
        service.index(IndexingRequest(document_id=document.id, request_id="bad"), owner=OWNER)
    assert "private" not in str(error.value)
    assert documents.get(document.id, owner=OWNER).status is DocumentStatus.FAILED
    assert chunks.list_for_document(document.id, owner=OWNER) == []
