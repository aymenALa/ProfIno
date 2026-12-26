from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from datetime import timedelta
from uuid import uuid4

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from .config import Settings, get_settings
from .contracts import (
    AnonymousSessionResponse,
    ErrorResponse,
    HealthResponse,
    ReadyResponse,
    RuntimeCapabilitiesResponse,
    SessionRevocationResponse,
    FieldError,
)
from .auth_routes import create_supabase_session, delete_supabase_session, get_supabase_session
from .email_auth_routes import router as email_auth_router
from .conversation_routes import router as conversation_router
from .rag_routes import router as rag_router
from .document_routes import router as document_router
from .profile_routes import router as profile_router
from .communication_preferences_routes import router as communication_preferences_router
from .privacy_routes import router as privacy_router
from .account_routes import router as account_router
from .roadmap_progress_routes import router as roadmap_progress_router
from .roadmap_planner_routes import router as roadmap_planner_router
from .resource_routes import router as resource_router
from .saved_resource_routes import router as saved_resource_router
from packages.auth.factory import create_auth_gateway
from packages.auth.gateway import AuthGateway
from packages.domain.identity import (
    ExpiredSessionError,
    IdentitySessionService,
    InMemoryIdentitySessionStore,
    RevokedSessionError,
    UnknownSessionError,
)
from packages.db.profile_repository import create_profile_repository
from packages.db.conversation_repository import create_conversation_repositories
from packages.db.document_repository import create_document_repository
from packages.db.document_chunk_repository import create_document_chunk_repository
from packages.domain.document import DocumentService
from packages.domain.chunking import DocumentChunkingService
from packages.domain.embedding import create_embedding_gateway
from packages.domain.indexing import DocumentIndexingService
from packages.extraction.parsers import create_document_extraction_service
from packages.domain.profile import ProfileService
from packages.domain.communication_preferences import CommunicationPreferencesService
from packages.domain.privacy import PrivacyDataService
from packages.domain.roadmap import profino_curriculum_roadmap
from packages.domain.roadmap_progress import RoadmapProgressService
from packages.db.roadmap_progress_repository import create_roadmap_progress_repository
from packages.domain.roadmap_planner import DeterministicRoadmapPlanner
from packages.storage.object_storage import create_object_storage
from packages.domain.quota import InMemoryQuotaRepository, QuotaService
from packages.domain.llm import create_llm_gateway
from packages.domain.context import DeterministicContextAssembler
from packages.domain.rag import RAGChatService
from packages.domain.runtime import available_rag_runtime_names, create_rag_runtimes, runtime_capability_snapshot
from packages.domain.youtube_resource_connector import YouTubeConnectorConfig, YouTubeResourceSourceConnector
from packages.domain.resource_connectors import FixtureResourceSourceConnector
from packages.domain.resource_source_registry import ResourceSourceRegistry
from packages.db.saved_learning_resource_repository import create_saved_learning_resource_repository
from packages.db.communication_preferences_repository import create_communication_preferences_repository
from packages.domain.saved_learning_resource import SavedLearningResourceService
from packages.domain.educational_agents import FakeEducationalAgentTree, NativeEducationalAgentExecutor
from packages.domain.llm import LLMModelIdentifier
from packages.domain.tools import ProfInoToolOrchestrator, ProfInoToolRegistry
from packages.domain.retrieval import InMemoryHybridRetriever
from packages.db.retrieval_repository import SupabaseRetrievalRepository
from packages.domain.conversation import (
    ChatTurnService,
    InMemoryConversationRepository,
    InMemoryMessageRepository,
)
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response


REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def _request_id(request: Request) -> str:
    request_id = getattr(request.state, "request_id", None)
    return request_id if isinstance(request_id, str) and request_id else str(uuid4())


class RequestIDMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        incoming_id = request.headers.get("x-request-id", "")
        request_id = incoming_id if REQUEST_ID_PATTERN.fullmatch(incoming_id) else str(uuid4())
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response


app = FastAPI(title="ProfIno API", version="0.1.0")
app.state.settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=app.state.settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Accept", "Content-Type", "X-Request-ID"],
)
app.add_middleware(RequestIDMiddleware)


@app.exception_handler(RequestValidationError)
async def request_validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Return field names only; validation payloads must not echo submitted values."""

    fields = []
    for error in exc.errors():
        location = ".".join(str(part) for part in error.get("loc", []) if part != "body")
        fields.append(FieldError(field=location or "request", message="This request field is invalid."))
    payload = ErrorResponse(
        error_code="VALIDATION_ERROR",
        message="The request is invalid.",
        request_id=_request_id(request),
        retryable=False,
        field_errors=fields,
    )
    return JSONResponse(status_code=422, content=payload.model_dump(mode="json"))


app.state.identity_session_service = IdentitySessionService(
    InMemoryIdentitySessionStore(),
    session_ttl=timedelta(seconds=app.state.settings.anonymous_session_ttl_seconds),
)
app.state.auth_gateway: AuthGateway = create_auth_gateway(app.state.settings)
app.state.profile_repository = create_profile_repository(app.state.settings)
app.state.profile_service = ProfileService(app.state.profile_repository)
app.state.communication_preferences_repository = create_communication_preferences_repository(app.state.settings)
app.state.communication_preferences_service = CommunicationPreferencesService(app.state.communication_preferences_repository)
app.state.roadmap_progress_repository = create_roadmap_progress_repository(app.state.settings)
app.state.roadmap_progress_service = RoadmapProgressService(
    app.state.roadmap_progress_repository,
    profino_curriculum_roadmap(),
)
app.state.roadmap_planner = DeterministicRoadmapPlanner()
app.state.saved_learning_resource_repository = create_saved_learning_resource_repository(app.state.settings)
app.state.saved_learning_resource_service = SavedLearningResourceService(
    app.state.saved_learning_resource_repository,
    {node.node_id for node in profino_curriculum_roadmap().nodes},
)
app.state.youtube_connector = YouTubeResourceSourceConnector(
    YouTubeConnectorConfig(
        enabled=app.state.settings.youtube_connector_enabled,
        api_key=app.state.settings.youtube_data_api_key,
        timeout_seconds=app.state.settings.youtube_api_timeout_seconds,
        max_results=app.state.settings.youtube_api_max_results,
        max_response_bytes=app.state.settings.youtube_api_max_response_bytes,
    )
)
app.state.resource_source_registry = ResourceSourceRegistry({
    "youtube": app.state.youtube_connector,
    "official_documentation": FixtureResourceSourceConnector(),
    "university_open_course": FixtureResourceSourceConnector(),
    "learning_platform": FixtureResourceSourceConnector(),
})
app.state.quota_repository = InMemoryQuotaRepository()
app.state.quota_service = QuotaService(
    app.state.quota_repository,
    request_limit_per_minute=app.state.settings.request_quota_per_minute,
    token_limit_per_day=app.state.settings.token_quota_per_day,
)
app.state.llm_gateway = create_llm_gateway(
    app.state.settings,
    quota_service=app.state.quota_service,
)
app.state.rag_runtimes = create_rag_runtimes(app.state.settings, app.state.llm_gateway)
app.state.rag_runtime = app.state.rag_runtimes[app.state.settings.runtime_provider]
app.state.conversation_repository, app.state.message_repository = create_conversation_repositories(
    app.state.settings
)
app.state.chat_turn_service = ChatTurnService(
    app.state.conversation_repository,
    app.state.message_repository,
    app.state.llm_gateway,
    app.state.quota_service,
    provider=app.state.settings.llm_provider,
    model=app.state.settings.llm_model,
)
app.state.document_repository = create_document_repository(app.state.settings)
app.state.document_chunk_repository = create_document_chunk_repository(app.state.settings)
app.state.object_storage = create_object_storage(app.state.settings)
app.state.document_service = DocumentService(
    app.state.document_repository,
    app.state.object_storage,
    max_size_bytes=app.state.settings.document_max_size_bytes,
    allowed_extensions=app.state.settings.document_allowed_extensions,
    allowed_mime_types=app.state.settings.document_allowed_mime_types,
)
app.state.privacy_service = PrivacyDataService(
    profile=app.state.profile_service,
    preferences=app.state.communication_preferences_service,
    progress=app.state.roadmap_progress_service,
    saved=app.state.saved_learning_resource_service,
    conversations=app.state.conversation_repository,
    documents=app.state.document_repository,
    chat_turn=app.state.chat_turn_service,
    document_service=app.state.document_service,
    document_chunks=app.state.document_chunk_repository,
)
app.state.document_extraction_service = create_document_extraction_service()
app.state.document_chunking_service = DocumentChunkingService(
    chunk_size=app.state.settings.chunk_target_size,
    overlap=app.state.settings.chunk_overlap,
    max_chunks=app.state.settings.chunk_max_chunks,
    max_chunk_size=app.state.settings.chunk_max_size,
    min_chunk_size=app.state.settings.chunk_min_size,
)
app.state.embedding_gateway = create_embedding_gateway(app.state.settings)
app.state.document_indexing_service = DocumentIndexingService(
    app.state.document_repository,
    app.state.object_storage,
    app.state.document_extraction_service,
    app.state.document_chunking_service,
    app.state.embedding_gateway,
    app.state.document_chunk_repository,
    embedding_provider=app.state.settings.embedding_provider,
    embedding_model=app.state.settings.embedding_model,
    embedding_dimension=app.state.settings.embedding_dimension,
    embedding_max_input_chars=app.state.settings.embedding_max_input_chars,
    embedding_max_batch_size=app.state.settings.embedding_max_batch_size,
    max_input_bytes=app.state.settings.document_max_size_bytes,
    max_output_chars=app.state.settings.document_max_extracted_text_chars,
)
app.state.retrieval_repository = (
    SupabaseRetrievalRepository(app.state.settings)
    if app.state.settings.persistence_backend.value == "supabase"
    else InMemoryHybridRetriever(app.state.document_chunk_repository)
)
app.state.rag_chat_service = RAGChatService(
    app.state.conversation_repository,
    app.state.message_repository,
    app.state.embedding_gateway,
    app.state.retrieval_repository,
    DeterministicContextAssembler(),
    app.state.llm_gateway,
    app.state.quota_service,
    document_repository=app.state.document_repository,
    embedding_provider=app.state.settings.embedding_provider,
    embedding_model=app.state.settings.embedding_model,
    embedding_dimension=app.state.settings.embedding_dimension,
    llm_provider=app.state.settings.llm_provider,
    llm_model=app.state.settings.llm_model,
    max_input_tokens=app.state.settings.llm_max_input_tokens,
    max_output_tokens=app.state.settings.llm_max_output_tokens,
    runtime=app.state.rag_runtime,
    runtimes=app.state.rag_runtimes,
    available_runtimes=available_rag_runtime_names(app.state.settings),
    default_runtime_name=app.state.settings.runtime_provider,
    educational_tree=FakeEducationalAgentTree(
        ProfInoToolOrchestrator(
            ProfInoToolRegistry(
                app.state.document_repository,
                enabled=app.state.settings.educational_tree_enabled,
            )
        ),
        enabled=app.state.settings.educational_tree_enabled,
    ),
    educational_executor=NativeEducationalAgentExecutor(
        app.state.llm_gateway,
        model=LLMModelIdentifier(
            provider=app.state.settings.llm_provider,
            model=app.state.settings.llm_model,
        ),
        max_input_tokens=app.state.settings.llm_max_input_tokens,
        max_output_tokens=app.state.settings.llm_max_output_tokens,
    ),
    educational_tree_enabled=app.state.settings.educational_tree_enabled,
    default_rag_mode=app.state.settings.rag_mode,
)
app.include_router(profile_router)
app.include_router(communication_preferences_router)
app.include_router(privacy_router)
app.include_router(email_auth_router)
app.include_router(account_router)
app.include_router(roadmap_progress_router)
app.include_router(roadmap_planner_router)
app.include_router(resource_router)
app.include_router(saved_resource_router)
app.include_router(conversation_router)
app.include_router(rag_router)
app.include_router(document_router)


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_identity_session_service(request: Request) -> IdentitySessionService:
    return request.app.state.identity_session_service


def get_auth_gateway(request: Request) -> AuthGateway:
    return request.app.state.auth_gateway


def _session_response(metadata, request: Request) -> AnonymousSessionResponse:
    return AnonymousSessionResponse(
        principal_type="anonymous",
        status=metadata.status,
        created_at=metadata.created_at,
        expires_at=metadata.expires_at,
        revoked_at=metadata.revoked_at,
        request_id=_request_id(request),
    )


def _error_response(
    request: Request,
    *,
    status_code: int,
    error_code: str,
    message: str,
    retryable: bool = False,
) -> JSONResponse:
    payload = ErrorResponse(
        error_code=error_code,
        message=message,
        request_id=_request_id(request),
        retryable=retryable,
    )
    return JSONResponse(status_code=status_code, content=payload.model_dump(mode="json"))


def _set_session_cookie(response: Response, request: Request, session_id: str) -> None:
    settings: Settings = request.app.state.settings
    response.set_cookie(
        key=settings.session_cookie_name,
        value=session_id,
        max_age=settings.anonymous_session_ttl_seconds,
        httponly=True,
        samesite=settings.session_cookie_same_site,
        secure=settings.session_cookie_secure,
        path="/",
    )


def _clear_session_cookie(response: Response, request: Request) -> None:
    settings: Settings = request.app.state.settings
    response.delete_cookie(
        key=settings.session_cookie_name,
        httponly=True,
        samesite=settings.session_cookie_same_site,
        secure=settings.session_cookie_secure,
        path="/",
    )


@app.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    return HealthResponse(status="ok", service="profino-api", request_id=_request_id(request))


@app.get("/ready", response_model=ReadyResponse)
async def ready(request: Request) -> ReadyResponse:
    return ReadyResponse(
        status="ready",
        service="profino-api",
        request_id=_request_id(request),
        checks={"application": "ok", "external_dependencies": "not_configured"},
    )


@app.get("/api/v1/runtime/capabilities", response_model=RuntimeCapabilitiesResponse)
async def runtime_capabilities(request: Request) -> RuntimeCapabilitiesResponse:
    return RuntimeCapabilitiesResponse(
        runtimes=runtime_capability_snapshot(request.app.state.settings),
        request_id=_request_id(request),
    )


@app.post(
    "/api/v1/sessions/anonymous",
    response_model=AnonymousSessionResponse,
    status_code=201,
)
async def create_anonymous_session(
    request: Request,
    service: IdentitySessionService = Depends(get_identity_session_service),
) -> Response:
    if request.app.state.settings.auth_backend.value == "supabase":
        return create_supabase_session(request)
    metadata = service.create_anonymous_session()
    response = JSONResponse(
        status_code=201,
        content=_session_response(metadata, request).model_dump(mode="json", exclude_none=True),
    )
    _set_session_cookie(response, request, metadata.scope.session_id)
    return response


@app.get("/api/v1/sessions/current", response_model=AnonymousSessionResponse)
async def get_current_anonymous_session(
    request: Request,
    service: IdentitySessionService = Depends(get_identity_session_service),
) -> Response:
    settings: Settings = request.app.state.settings
    if settings.auth_backend.value == "supabase":
        return get_supabase_session(request)
    session_id = request.cookies.get(settings.session_cookie_name)
    if not session_id:
        return _error_response(
            request,
            status_code=401,
            error_code="ANONYMOUS_SESSION_MISSING",
            message="An anonymous session cookie is required.",
        )
    try:
        metadata = service.resolve_active_session(session_id)
    except UnknownSessionError:
        return _error_response(
            request,
            status_code=401,
            error_code="ANONYMOUS_SESSION_UNKNOWN",
            message="The anonymous session is not recognized.",
        )
    except ExpiredSessionError:
        return _error_response(
            request,
            status_code=401,
            error_code="ANONYMOUS_SESSION_EXPIRED",
            message="The anonymous session has expired.",
        )
    except RevokedSessionError:
        return _error_response(
            request,
            status_code=401,
            error_code="ANONYMOUS_SESSION_REVOKED",
            message="The anonymous session has been revoked.",
        )
    except Exception:
        return _error_response(
            request,
            status_code=500,
            error_code="SESSION_INTERNAL_ERROR",
            message="The session could not be resolved.",
            retryable=True,
        )
    return JSONResponse(
        status_code=200,
        content=_session_response(metadata, request).model_dump(mode="json", exclude_none=True),
    )


@app.delete("/api/v1/sessions/current", response_model=SessionRevocationResponse)
async def delete_current_anonymous_session(
    request: Request,
    service: IdentitySessionService = Depends(get_identity_session_service),
) -> Response:
    settings: Settings = request.app.state.settings
    if settings.auth_backend.value == "supabase":
        return delete_supabase_session(request)
    session_id = request.cookies.get(settings.session_cookie_name)
    if not session_id:
        response = JSONResponse(
            status_code=200,
            content=SessionRevocationResponse(
                status="revoked", request_id=_request_id(request)
            ).model_dump(mode="json"),
        )
        _clear_session_cookie(response, request)
        return response
    try:
        service.revoke_session(session_id)
    except UnknownSessionError:
        return _error_response(
            request,
            status_code=401,
            error_code="ANONYMOUS_SESSION_UNKNOWN",
            message="The anonymous session is not recognized.",
        )
    except Exception:
        return _error_response(
            request,
            status_code=500,
            error_code="SESSION_INTERNAL_ERROR",
            message="The session could not be revoked.",
            retryable=True,
        )
    response = JSONResponse(
        status_code=200,
        content=SessionRevocationResponse(
            status="revoked", request_id=_request_id(request)
        ).model_dump(mode="json"),
    )
    _clear_session_cookie(response, request)
    return response
