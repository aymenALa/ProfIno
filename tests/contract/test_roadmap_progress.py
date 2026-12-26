from __future__ import annotations

from uuid import UUID

import pytest

from packages.domain.roadmap import profino_curriculum_roadmap
from packages.domain.roadmap_progress import (
    InMemoryRoadmapProgressRepository,
    RoadmapProgressAnonymousForbidden,
    RoadmapProgressNotFound,
    RoadmapProgressService,
)


OWNER_A = UUID("11111111-1111-4111-8111-111111111111")
OWNER_B = UUID("22222222-2222-4222-8222-222222222222")


def test_progress_is_private_idempotent_and_resettable() -> None:
    service = RoadmapProgressService(InMemoryRoadmapProgressRepository(), profino_curriculum_roadmap())
    record = service.update_progress(owner_id=OWNER_A, is_anonymous=False, node_id="learning-workflow", changes={"status": "studying"})
    assert record.status == "studying"
    assert record.started_at is not None
    service.update_progress(owner_id=OWNER_A, is_anonymous=False, node_id="learning-workflow", changes={"status": "completed"})
    assert service.get_progress(owner_id=OWNER_A, is_anonymous=False, node_id="learning-workflow").status == "completed"
    assert service.list_progress(owner_id=OWNER_B, is_anonymous=False) == []
    service.reset_progress(owner_id=OWNER_A, is_anonymous=False, node_id="learning-workflow")
    with pytest.raises(RoadmapProgressNotFound):
        service.get_progress(owner_id=OWNER_A, is_anonymous=False, node_id="learning-workflow")


def test_progress_rejects_anonymous_unknown_nodes_and_client_owner_fields() -> None:
    service = RoadmapProgressService(InMemoryRoadmapProgressRepository(), profino_curriculum_roadmap())
    with pytest.raises(RoadmapProgressAnonymousForbidden):
        service.list_progress(owner_id=OWNER_A, is_anonymous=True)
    with pytest.raises(Exception):
        service.update_progress(owner_id=OWNER_A, is_anonymous=False, node_id="unknown", changes={"status": "completed"})
    record = service.update_progress(owner_id=OWNER_A, is_anonymous=False, node_id="learning-workflow", changes={"status": "completed", "owner_id": OWNER_B})
    assert record.owner_id == OWNER_A


def test_progress_status_and_note_contracts_are_bounded() -> None:
    from apps.api.app.contracts import RoadmapProgressUpdateRequest

    assert RoadmapProgressUpdateRequest.model_validate({"status": "needs_review", "private_note": "  Review\nthis  "}).private_note == "Review this"
    with pytest.raises(Exception):
        RoadmapProgressUpdateRequest.model_validate({"status": "invalid"})
    with pytest.raises(Exception):
        RoadmapProgressUpdateRequest.model_validate({"owner_id": str(OWNER_A)})
