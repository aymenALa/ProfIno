from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest

from packages.domain.communication_preferences import CommunicationPreferencesService, InMemoryCommunicationPreferencesRepository
from packages.domain.privacy import PrivacyAnonymousForbidden, PrivacyDataService
from packages.domain.profile import InMemoryProfileRepository, ProfileRecord, ProfileService
from packages.domain.roadmap import profino_curriculum_roadmap
from packages.domain.roadmap_progress import InMemoryRoadmapProgressRepository, RoadmapProgressService
from packages.domain.saved_learning_resource import InMemorySavedLearningResourceRepository, SavedLearningResourceService


USER_ID = UUID("11111111-1111-4111-8111-111111111111")
ROOT = Path(__file__).resolve().parents[2]


class Identity:
    is_anonymous = False
    principal_type = "authenticated"
    principal_id = USER_ID
    session_id = None


def service() -> PrivacyDataService:
    return PrivacyDataService(
        profile=ProfileService(InMemoryProfileRepository()),
        preferences=CommunicationPreferencesService(InMemoryCommunicationPreferencesRepository()),
        progress=RoadmapProgressService(InMemoryRoadmapProgressRepository(), profino_curriculum_roadmap()),
        saved=SavedLearningResourceService(InMemorySavedLearningResourceRepository(), {node.node_id for node in profino_curriculum_roadmap().nodes}),
    )


def test_privacy_summary_is_bounded_and_shared_curriculum_is_not_exported() -> None:
    result = service().summary(owner_id=USER_ID, identity=Identity())
    assert {item.category for item in result.categories} == {
        "profile", "communication_preferences", "roadmap_progress", "saved_resources",
        "conversations", "documents", "chunks", "storage_objects",
    }
    assert "curriculum" not in result.model_dump()


def test_privacy_summary_does_not_count_synthesized_opt_out_defaults() -> None:
    result = service().summary(owner_id=USER_ID, identity=Identity())
    counts = {item.category: item.count for item in result.categories}
    assert counts["communication_preferences"] == 0
    record = next(item for item in result.categories if item.category == "communication_preferences")
    assert record.persisted is False


def test_privacy_summary_marks_unavailable_repository_without_exposing_details() -> None:
    value = service()
    value.progress._repository.list = lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("secret"))
    result = value.summary(owner_id=USER_ID, identity=Identity(), request_id="summary-test")
    progress = next(item for item in result.categories if item.category == "roadmap_progress")
    assert progress.status == "unavailable"
    assert progress.count is None
    assert progress.error_category == "repository_unavailable"
    assert "secret" not in result.model_dump_json()
    diagnostic = next(item for item in result.diagnostics if item.category == "roadmap_progress")
    assert diagnostic.request_id == "summary-test"
    assert diagnostic.error_category == "repository_unavailable"


def test_privacy_summary_keeps_other_categories_when_multiple_repositories_fail() -> None:
    value = service()
    value.progress._repository.list = lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("progress"))
    value.saved._repository.list = lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("saved"))
    result = value.summary(owner_id=USER_ID, identity=Identity())
    statuses = {item.category: item.status for item in result.categories}
    assert statuses["profile"] == "already_empty"
    assert statuses["roadmap_progress"] == "unavailable"
    assert statuses["saved_resources"] == "unavailable"
    assert "repository_unavailable" in result.model_dump_json()
    assert '"error_category":"progress"' not in result.model_dump_json()
    assert '"error_category":"saved"' not in result.model_dump_json()


def test_private_persistence_grants_are_additive_and_keep_rls_as_authority() -> None:
    migration = next(
        path for path in (ROOT / "supabase/migrations").glob("20261227100000_private_persistence_authenticated_grants.sql")
    ).read_text(encoding="utf-8")
    for table in ("communication_preferences", "roadmap_progress", "saved_learning_resources"):
        assert f"grant select, insert, update, delete on table public.{table} to authenticated;" in migration
    assert "create policy" not in migration
    assert "service_role" not in migration
    assert "to anon" not in migration


def test_privacy_requires_permanent_authenticated_identity() -> None:
    anonymous = Identity()
    anonymous.is_anonymous = True
    with pytest.raises(PrivacyAnonymousForbidden):
        service().summary(owner_id=USER_ID, identity=anonymous)


def test_complete_deletion_reports_all_categories_without_shared_data() -> None:
    class Conversations:
        def list_owned(self, owner, *, limit, access_token=None): return []

    class Chat:
        def delete(self, **kwargs): return None

    class Documents:
        def list_owned(self, *, owner, limit, access_token=None): return []

    class Chunks:
        def delete_for_document(self, *args, **kwargs): return 0

    class DocumentService:
        def delete(self, *args, **kwargs): return None

    value = service()
    value.conversations = Conversations()
    value.chat_turn = Chat()
    value.documents = Documents()
    value.document_chunks = Chunks()
    value.document_service = DocumentService()
    result = value.delete_all_complete(owner_id=USER_ID, identity=Identity())
    assert result.failed == []
    assert result.not_verified == []
    assert {item.category: item.status for item in result.statuses}["storage_objects"] == "already_empty"
    assert set(result.completed) == {"communication_preferences", "roadmap_progress", "saved_resources", "conversations", "documents", "chunks", "storage_objects", "profile"}


def test_partial_deletion_reports_safe_failed_categories_without_provider_details() -> None:
    value = service()
    value.preferences._repository.delete = lambda owner_id, access_token=None: (_ for _ in ()).throw(RuntimeError("provider secret"))
    result = value.delete_all_complete(owner_id=USER_ID, identity=Identity())
    statuses = {item.category: item.status for item in result.statuses}
    assert statuses["communication_preferences"] == "failed"
    assert "provider secret" not in result.model_dump_json()


def test_profile_failure_is_reported_as_failed_without_raw_error() -> None:
    value = service()
    value.profile.delete_profile = lambda **kwargs: (_ for _ in ()).throw(RuntimeError("profile provider secret"))
    result = value.delete_all_complete(owner_id=USER_ID, identity=Identity())
    statuses = {item.category: item.status for item in result.statuses}
    assert statuses["profile"] == "failed"
    assert "profile provider secret" not in result.model_dump_json()


def test_profile_delete_is_not_recreated_by_followup_privacy_summary() -> None:
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    repository = InMemoryProfileRepository({
        USER_ID: ProfileRecord(id=USER_ID, created_at=now, updated_at=now),
    })
    value = service()
    value.profile = ProfileService(repository)

    result = value.delete_all_complete(owner_id=USER_ID, identity=Identity())
    assert {item.category: item.status for item in result.statuses}["profile"] == "deleted"

    summary = value.summary(owner_id=USER_ID, identity=Identity())
    counts = {item.category: item.count for item in summary.categories}
    assert counts["profile"] == 0
    assert repository.get(USER_ID) is None


def test_unverified_storage_is_reported_without_claiming_cleanup() -> None:
    class Documents:
        def list_owned(self, *, owner, limit, access_token=None): return [SimpleNamespace(id=USER_ID)]

    class Chunks:
        def delete_for_document(self, *args, **kwargs): return 0
        def list_for_document(self, *args, **kwargs): raise RuntimeError("verification unavailable")

    class DocumentService:
        def delete(self, *args, **kwargs): return None

    value = service()
    value.documents = Documents()
    value.document_chunks = Chunks()
    value.document_service = DocumentService()
    result = value.delete_all_complete(owner_id=USER_ID, identity=Identity())
    statuses = {item.category: item.status for item in result.statuses}
    assert statuses["chunks"] == "not_verified"
    assert statuses["storage_objects"] == "not_verified"


def test_storage_verification_reports_deleted_without_exposing_paths() -> None:
    class Documents:
        def list_owned(self, *, owner, limit, access_token=None): return [SimpleNamespace(id=USER_ID, storage_path="private/path.txt")]

    class Chunks:
        def delete_for_document(self, *args, **kwargs): return 1
        def list_for_document(self, *args, **kwargs): return []

    class DocumentService:
        def delete(self, *args, **kwargs): return None
        def count_existing_storage_objects(self, documents, *, owner, access_token=None): return 0

    value = service()
    value.documents = Documents()
    value.document_chunks = Chunks()
    value.document_service = DocumentService()
    result = value.delete_all_complete(owner_id=USER_ID, identity=Identity())
    statuses = {item.category: item for item in result.statuses}
    assert statuses["storage_objects"].status == "deleted"
    assert "private/path.txt" not in result.model_dump_json()
