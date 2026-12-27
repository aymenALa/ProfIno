from __future__ import annotations

from typing import Callable, Literal
import logging
from time import monotonic
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .conversation import ConversationOwner
from .document import DocumentOwner
from .profile import ProfileNotFound

PrivacyCategory = Literal[
    "profile", "communication_preferences", "roadmap_progress", "saved_resources",
    "conversations", "documents", "chunks", "storage_objects",
]
PrivacyResultCategory = Literal["deleted", "already_empty", "failed", "not_verified"]
PrivacySummaryCategory = Literal["available", "already_empty", "unavailable"]
PRIVACY_DELETE_CATEGORIES: tuple[PrivacyCategory, ...] = (
    "profile", "communication_preferences", "roadmap_progress", "saved_resources",
    "conversations", "documents", "chunks", "storage_objects",
)
_LOGGER = logging.getLogger(__name__)


class PrivacyError(ValueError):
    pass


class PrivacyAnonymousForbidden(PrivacyError):
    pass


class PrivacyRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str
    count: int | None = None
    persisted: bool = True
    status: PrivacySummaryCategory = "available"
    error_category: str | None = None


class PrivacyDiagnostic(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str
    status: PrivacySummaryCategory
    error_category: str | None = None
    request_id: str
    duration_ms: int


class PrivacySummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    categories: list[PrivacyRecord]
    diagnostics: list[PrivacyDiagnostic] = Field(default_factory=list)


class PrivacyCategoryStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: PrivacyCategory
    status: PrivacyResultCategory
    count: int | None = None


class PrivacyDeletionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statuses: list[PrivacyCategoryStatus]

    @property
    def completed(self) -> list[str]:
        return [item.category for item in self.statuses if item.status in {"deleted", "already_empty"}]

    @property
    def failed(self) -> list[str]:
        return [item.category for item in self.statuses if item.status == "failed"]

    @property
    def not_verified(self) -> list[str]:
        return [item.category for item in self.statuses if item.status == "not_verified"]


class PrivacyDataService:
    """Bounded privacy projection over existing caller-scoped application services."""

    def __init__(self, *, profile, preferences, progress, saved, conversations=None, documents=None, chat_turn=None, document_service=None, document_chunks=None) -> None:
        self.profile = profile
        self.preferences = preferences
        self.progress = progress
        self.saved = saved
        self.conversations = conversations
        self.documents = documents
        self.chat_turn = chat_turn
        self.document_service = document_service
        self.document_chunks = document_chunks

    def _check(self, is_anonymous: bool) -> None:
        if is_anonymous:
            raise PrivacyAnonymousForbidden()

    def _owned(self, owner_id, identity, access_token):
        return owner_id, identity.principal_type, identity.principal_id, identity.session_id, access_token

    def collect(self, *, owner_id: UUID, identity, access_token: str | None = None) -> dict[str, object]:
        self._check(identity.is_anonymous)
        progress = self.progress.list_progress(owner_id=owner_id, is_anonymous=False, access_token=access_token)
        saved = self.saved.list(owner_id=owner_id, is_anonymous=False, access_token=access_token)
        preferences = self.preferences.get_persisted(owner_id=owner_id, is_anonymous=False, access_token=access_token)
        profile = None
        try:
            profile = self.profile.get_profile(user_id=owner_id, is_anonymous=False, access_token=access_token)
        except Exception:
            profile = None
        result: dict[str, object] = {
            "profile": profile.model_dump(mode="json", exclude={"id"}) if profile else None,
            "communication_preferences": preferences.model_dump(mode="json", exclude={"owner_id"}) if preferences else None,
            "roadmap_progress": [item.model_dump(mode="json", exclude={"owner_id"}) for item in progress[:100]],
            "saved_resources": [item.model_dump(mode="json", exclude={"owner_id", "canonical_url"}) for item in saved[:100]],
        }
        conversation_owner = ConversationOwner(principal_type=identity.principal_type, principal_id=identity.principal_id, session_id=identity.session_id)
        document_owner = DocumentOwner(principal_type=identity.principal_type, principal_id=identity.principal_id, session_id=identity.session_id)
        result["conversations"] = [] if self.conversations is None else [
            {"id": str(item.id), "title": item.title, "status": item.status, "created_at": item.created_at, "updated_at": item.updated_at}
            for item in self.conversations.list_owned(conversation_owner, limit=100, access_token=access_token)
        ]
        result["documents"] = [] if self.documents is None else [
            {"id": str(item.id), "filename": item.original_filename, "content_type": item.content_type, "size_bytes": item.size_bytes, "status": item.status, "created_at": item.created_at, "updated_at": item.updated_at}
            for item in self.documents.list_owned(owner=document_owner, limit=100, access_token=access_token)
        ]
        return result

    def summary(
        self,
        *,
        owner_id: UUID,
        identity,
        access_token: str | None = None,
        request_id: str = "privacy-summary",
    ) -> PrivacySummary:
        self._check(identity.is_anonymous)
        categories: list[PrivacyRecord] = []
        diagnostics: list[PrivacyDiagnostic] = []

        def add(
            category: str,
            operation: Callable[[], tuple[int | None, bool]],
            *,
            persisted: bool = True,
        ) -> None:
            started = monotonic()
            try:
                count, is_persisted = operation()
                status: PrivacySummaryCategory = "available" if count else "already_empty"
                record = PrivacyRecord(
                    category=category,
                    count=count,
                    persisted=is_persisted if category == "communication_preferences" else persisted,
                    status=status,
                )
                error_category = None
            except Exception:
                status = "unavailable"
                record = PrivacyRecord(
                    category=category,
                    count=None,
                    persisted=persisted,
                    status=status,
                    error_category="repository_unavailable",
                )
                error_category = "repository_unavailable"
            duration_ms = min(60_000, int((monotonic() - started) * 1000))
            categories.append(record)
            diagnostics.append(
                PrivacyDiagnostic(
                    category=category,
                    status=status,
                    error_category=error_category,
                    request_id=request_id,
                    duration_ms=duration_ms,
                )
            )
            _LOGGER.info(
                "privacy summary category=%s status=%s error_category=%s request_id=%s duration_ms=%d",
                category,
                status,
                error_category or "none",
                request_id,
                duration_ms,
            )

        def profile_count() -> tuple[int, bool]:
            try:
                profile = self.profile.get_profile(
                    user_id=owner_id, is_anonymous=False, access_token=access_token
                )
            except ProfileNotFound:
                return 0, True
            return (1 if profile else 0, True)

        add("profile", profile_count)
        def preference_count() -> tuple[int, bool]:
            record = self.preferences.get_persisted(
                owner_id=owner_id, is_anonymous=False, access_token=access_token
            )
            return (1 if record else 0, record is not None)

        add("communication_preferences", preference_count, persisted=False)
        add(
            "roadmap_progress",
            lambda: (
                len(self.progress.list_progress(owner_id=owner_id, is_anonymous=False, access_token=access_token)),
                True,
            ),
        )
        add(
            "saved_resources",
            lambda: (
                len(self.saved.list(owner_id=owner_id, is_anonymous=False, access_token=access_token)),
                True,
            ),
        )

        owner = ConversationOwner(
            principal_type=identity.principal_type,
            principal_id=identity.principal_id,
            session_id=identity.session_id,
        )
        document_owner = DocumentOwner(
            principal_type=identity.principal_type,
            principal_id=identity.principal_id,
            session_id=identity.session_id,
        )
        add(
            "conversations",
            lambda: (
                0
                if self.conversations is None
                else len(self.conversations.list_owned(owner, limit=100, access_token=access_token)),
                True,
            ),
        )

        document_items: list[object] | None = None

        def document_count() -> tuple[int | None, bool]:
            nonlocal document_items
            if self.documents is None:
                document_items = []
            else:
                document_items = self.documents.list_owned(
                    owner=document_owner, limit=100, access_token=access_token
                )
            return len(document_items), True

        add("documents", document_count)
        if document_items == []:
            add("chunks", lambda: (0, True))
            add("storage_objects", lambda: (0, True))
        else:
            add(
                "chunks",
                lambda: (_ for _ in ()).throw(RuntimeError("verification boundary")),
                persisted=False,
            )
            add(
                "storage_objects",
                lambda: (_ for _ in ()).throw(RuntimeError("verification boundary")),
                persisted=False,
            )

        return PrivacySummary(categories=categories, diagnostics=diagnostics)

    def delete_category(self, *, owner_id: UUID, identity, category: PrivacyCategory, access_token: str | None = None) -> None:
        self._check(identity.is_anonymous)
        if category == "communication_preferences":
            self.preferences.delete(owner_id=owner_id, is_anonymous=False, access_token=access_token, request_id="privacy-delete")
        elif category == "roadmap_progress":
            for item in self.progress.list_progress(owner_id=owner_id, is_anonymous=False, access_token=access_token):
                self.progress.reset_progress(owner_id=owner_id, is_anonymous=False, node_id=item.node_id, access_token=access_token)
        elif category == "saved_resources":
            for item in self.saved.list(owner_id=owner_id, is_anonymous=False, access_token=access_token):
                self.saved.remove(owner_id=owner_id, is_anonymous=False, resource_id=item.id, access_token=access_token)

    def delete_all_supported(self, *, owner_id: UUID, identity, access_token: str | None = None) -> None:
        for category in ("communication_preferences", "roadmap_progress", "saved_resources"):
            self.delete_category(owner_id=owner_id, identity=identity, category=category, access_token=access_token)

    def delete_all_complete(self, *, owner_id: UUID, identity, access_token: str | None = None, request_id: str = "privacy-delete") -> PrivacyDeletionResult:
        self._check(identity.is_anonymous)
        owner = ConversationOwner(principal_type=identity.principal_type, principal_id=identity.principal_id, session_id=identity.session_id)
        document_owner = DocumentOwner(principal_type=identity.principal_type, principal_id=identity.principal_id, session_id=identity.session_id)
        statuses: list[PrivacyCategoryStatus] = []

        def run(category: PrivacyCategory, operation: Callable[[], PrivacyCategoryStatus]) -> None:
            started = monotonic()
            try:
                result = operation()
            except Exception:
                result = PrivacyCategoryStatus(category=category, status="failed")
            statuses.append(result)
            _LOGGER.info(
                "privacy deletion category=%s status=%s request_id=%s duration_ms=%d",
                category, result.status, request_id, min(60_000, int((monotonic() - started) * 1000)),
            )

        def delete_preferences() -> PrivacyCategoryStatus:
            deleted = self.preferences.delete(owner_id=owner_id, is_anonymous=False, access_token=access_token, request_id=request_id)
            return PrivacyCategoryStatus(category="communication_preferences", status="deleted" if deleted else "already_empty", count=1 if deleted else 0)

        def delete_progress() -> PrivacyCategoryStatus:
            items = self.progress.list_progress(owner_id=owner_id, is_anonymous=False, access_token=access_token)
            for item in items:
                self.progress.reset_progress(owner_id=owner_id, is_anonymous=False, node_id=item.node_id, access_token=access_token)
            return PrivacyCategoryStatus(category="roadmap_progress", status="deleted" if items else "already_empty", count=len(items))

        def delete_saved() -> PrivacyCategoryStatus:
            items = self.saved.list(owner_id=owner_id, is_anonymous=False, access_token=access_token)
            for item in items:
                self.saved.remove(owner_id=owner_id, is_anonymous=False, resource_id=item.id, access_token=access_token)
            return PrivacyCategoryStatus(category="saved_resources", status="deleted" if items else "already_empty", count=len(items))

        run("communication_preferences", delete_preferences)
        run("roadmap_progress", delete_progress)
        run("saved_resources", delete_saved)

        if self.conversations is not None and self.chat_turn is not None:
            def delete_conversations() -> PrivacyCategoryStatus:
                items = self.conversations.list_owned(owner, limit=100, access_token=access_token)
                for item in items:
                    self.chat_turn.delete(owner=owner, conversation_id=item.id, request_id=request_id, access_token=access_token)
                return PrivacyCategoryStatus(category="conversations", status="deleted" if items else "already_empty", count=len(items))
            run("conversations", delete_conversations)
        else:
            run("conversations", lambda: PrivacyCategoryStatus(category="conversations", status="already_empty", count=0))

        if self.documents is not None and self.document_service is not None and self.document_chunks is not None:
            chunk_status: PrivacyResultCategory = "already_empty"
            chunk_count = 0
            storage_status: PrivacyResultCategory = "already_empty"
            storage_count = 0
            def delete_documents() -> PrivacyCategoryStatus:
                nonlocal chunk_status, chunk_count, storage_status, storage_count
                items = self.documents.list_owned(owner=document_owner, limit=100, access_token=access_token)
                storage_paths = list(items)
                for item in items:
                    deleted_chunks = self.document_chunks.delete_for_document(item.id, owner=document_owner, access_token=access_token)
                    self.document_service.delete(item.id, owner=document_owner, access_token=access_token)
                    try:
                        remaining_chunks = self.document_chunks.list_for_document(item.id, owner=document_owner, access_token=access_token)
                    except Exception:
                        chunk_status = "not_verified"
                    else:
                        if remaining_chunks:
                            chunk_status = "failed"
                            chunk_count += len(remaining_chunks)
                        elif deleted_chunks:
                            chunk_status = "deleted"
                if statuses and statuses[-1].status != "failed" and storage_paths:
                    try:
                        storage_count = self.document_service.count_existing_storage_objects(
                            storage_paths, owner=document_owner, access_token=access_token,
                        )
                    except Exception:
                        storage_status = "not_verified"
                    else:
                        storage_status = "failed" if storage_count else "deleted"
                return PrivacyCategoryStatus(category="documents", status="deleted" if items else "already_empty", count=len(items))
            run("documents", delete_documents)
            if statuses[-1].status == "failed":
                chunk_status = "not_verified"
                storage_status = "not_verified"
            run("chunks", lambda: PrivacyCategoryStatus(category="chunks", status=chunk_status, count=chunk_count))
            run("storage_objects", lambda: PrivacyCategoryStatus(category="storage_objects", status=storage_status, count=storage_count))
        else:
            run("documents", lambda: PrivacyCategoryStatus(category="documents", status="already_empty", count=0))
            run("chunks", lambda: PrivacyCategoryStatus(category="chunks", status="already_empty", count=0))
            run("storage_objects", lambda: PrivacyCategoryStatus(category="storage_objects", status="already_empty", count=0))

        run("profile", lambda: (lambda deleted: PrivacyCategoryStatus(category="profile", status="deleted" if deleted else "already_empty", count=1 if deleted else 0))(self.profile.delete_profile(user_id=owner_id, is_anonymous=False, access_token=access_token, request_id=request_id)))
        return PrivacyDeletionResult(statuses=statuses)
