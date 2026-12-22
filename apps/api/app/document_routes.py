from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import JSONResponse

from packages.domain.document import (
    DocumentCleanupFailed,
    DocumentError,
    DocumentNotFound,
    DocumentOwner,
    DocumentProviderTimeout,
    DocumentProviderUnavailable,
    DocumentService,
    DocumentValidationError,
)
from packages.domain.indexing import DocumentIndexingService, IndexingError, IndexingRequest

from .contracts import DocumentListItem, DocumentListResponse, DocumentResponse, ErrorResponse, IndexingResponse
from .request_identity import (
    RequestIdentityContext,
    get_request_identity,
    get_request_identity_access_token,
)


router = APIRouter(prefix="/api/v1/documents", tags=["documents"])


def _owner(identity: RequestIdentityContext) -> DocumentOwner:
    return DocumentOwner(
        principal_type=identity.principal_type,
        principal_id=identity.principal_id,
        session_id=identity.session_id,
    )


def _service(request: Request) -> DocumentService:
    return request.app.state.document_service


def _indexing_service(request: Request) -> DocumentIndexingService:
    return request.app.state.document_indexing_service


def _error(request: Request, error: DocumentError) -> JSONResponse:
    payload = ErrorResponse(
        error_code=error.error_code,
        message=error.message,
        request_id=request.state.request_id,
        retryable=error.retryable,
    )
    return JSONResponse(status_code=error.status_code, content=payload.model_dump(mode="json"))


def _response(document, request: Request) -> DocumentResponse:
    return DocumentResponse(
        id=str(document.id),
        original_filename=document.original_filename,
        content_type=document.content_type,
        size_bytes=document.size_bytes,
        checksum_sha256=document.checksum_sha256,
        status=document.status.value,
        created_at=document.created_at,
        request_id=request.state.request_id,
    )


def _list_item(document) -> DocumentListItem:
    return DocumentListItem(
        id=str(document.id),
        original_filename=document.original_filename,
        content_type=document.content_type,
        size_bytes=document.size_bytes,
        checksum_sha256=document.checksum_sha256,
        status=document.status.value,
        source_type=document.source_type.value,
        page_count=document.page_count,
        created_at=document.created_at,
        updated_at=document.updated_at,
        expires_at=document.expires_at,
    )


@router.get("", response_model=DocumentListResponse)
def list_documents(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    identity: RequestIdentityContext = Depends(get_request_identity),
) -> DocumentListResponse | JSONResponse:
    try:
        documents = request.app.state.document_repository.list_owned(
            owner=_owner(identity),
            limit=limit,
            access_token=get_request_identity_access_token(request),
        )
        return DocumentListResponse(
            documents=[_list_item(document) for document in documents],
            limit=limit,
            request_id=request.state.request_id,
        )
    except DocumentError as error:
        return _error(request, error)


@router.post("", response_model=DocumentResponse, status_code=201)
def upload_document(
    request: Request,
    file: UploadFile = File(...),
    identity: RequestIdentityContext = Depends(get_request_identity),
    service: DocumentService = Depends(_service),
) -> DocumentResponse | JSONResponse:
    settings = request.app.state.settings
    content = bytearray()
    try:
        while len(content) <= settings.document_max_size_bytes:
            chunk = file.file.read(min(1024 * 1024, settings.document_max_size_bytes + 1 - len(content)))
            if not chunk:
                break
            content.extend(chunk)
            if len(content) > settings.document_max_size_bytes:
                break
        document = service.upload(
            owner=_owner(identity),
            filename=file.filename or "",
            content_type=file.content_type or "",
            content=bytes(content),
            request_id=request.state.request_id,
            access_token=get_request_identity_access_token(request),
        )
        return _response(document, request)
    except DocumentError as error:
        return _error(request, error)
    finally:
        file.file.close()


@router.get("/{document_id}", response_model=DocumentResponse)
def get_document(
    document_id: UUID,
    request: Request,
    identity: RequestIdentityContext = Depends(get_request_identity),
    service: DocumentService = Depends(_service),
) -> DocumentResponse | JSONResponse:
    try:
        document = service.get(
            document_id,
            owner=_owner(identity),
            access_token=get_request_identity_access_token(request),
        )
        return _response(document, request)
    except DocumentError as error:
        return _error(request, error)


@router.delete("/{document_id}", response_model=DocumentResponse)
def delete_document(
    document_id: UUID,
    request: Request,
    identity: RequestIdentityContext = Depends(get_request_identity),
    service: DocumentService = Depends(_service),
) -> DocumentResponse | JSONResponse:
    try:
        document = service.delete(
            document_id,
            owner=_owner(identity),
            access_token=get_request_identity_access_token(request),
        )
        return _response(document, request)
    except DocumentError as error:
        return _error(request, error)


@router.post("/{document_id}/index", response_model=IndexingResponse)
def index_document(
    document_id: UUID,
    request: Request,
    identity: RequestIdentityContext = Depends(get_request_identity),
    service: DocumentIndexingService = Depends(_indexing_service),
) -> IndexingResponse | JSONResponse:
    try:
        result = service.index(
            IndexingRequest(document_id=document_id, request_id=request.state.request_id),
            owner=_owner(identity),
            access_token=get_request_identity_access_token(request),
        )
        return IndexingResponse(
            document_id=str(result.document_id),
            status="ready",
            chunk_count=result.chunk_count,
            embedded_count=result.embedded_count,
            embedding_model=result.embedding_model,
            embedding_dimension=result.embedding_dimension,
            started_at=result.started_at,
            completed_at=result.completed_at,
            request_id=request.state.request_id,
        )
    except IndexingError as error:
        payload = ErrorResponse(
            error_code=error.error_code,
            message=error.message,
            request_id=request.state.request_id,
            retryable=error.retryable,
        )
        return JSONResponse(status_code=error.status_code, content=payload.model_dump(mode="json"))
