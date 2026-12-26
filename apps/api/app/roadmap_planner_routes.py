from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from packages.domain.profile import ProfileAnonymousForbidden, ProfileNotFound, learner_profile_context
from packages.domain.roadmap_planner import RoadmapPlannerError, planner_request_from_profile

from .contracts import ErrorResponse, PersonalizedRoadmapRequest, PersonalizedRoadmapResponse
from .request_identity import RequestIdentityContext, get_request_identity, get_request_identity_access_token


router = APIRouter(prefix="/api/v1/roadmaps", tags=["roadmap-planner"])


def _error(request: Request, status_code: int, code: str, message: str, retryable: bool = False) -> JSONResponse:
    payload = ErrorResponse(error_code=code, message=message, request_id=request.state.request_id, retryable=retryable)
    return JSONResponse(status_code=status_code, content=payload.model_dump(mode="json"))


@router.post("/personalized", response_model=PersonalizedRoadmapResponse)
async def personalize_roadmap(
    request: Request,
    identity: RequestIdentityContext = Depends(get_request_identity),
):
    try:
        payload = PersonalizedRoadmapRequest.model_validate(await request.json())
    except ValidationError:
        return _error(request, 422, "ROADMAP_PLANNER_INVALID_REQUEST", "The roadmap planning request is invalid.")
    except Exception:
        return _error(request, 422, "ROADMAP_PLANNER_INVALID_REQUEST", "The roadmap planning request must be a JSON object.")

    try:
        profile = request.app.state.profile_service.get_profile(
            user_id=identity.user_id or identity.principal_id,
            is_anonymous=identity.is_anonymous,
            access_token=get_request_identity_access_token(request),
        )
        planner_request = planner_request_from_profile(
            learner_profile_context(profile),
            selected_subject=payload.selected_subject,
            learning_goal=payload.learning_goal,
            available_time_minutes=payload.available_time_minutes,
            free_only=payload.free_only,
        )
        roadmap = request.app.state.roadmap_planner.plan(planner_request, request_id=request.state.request_id, quota_principal=None)
        return PersonalizedRoadmapResponse(roadmap=roadmap.model_dump(mode="json"), request_id=request.state.request_id)
    except ProfileAnonymousForbidden:
        return _error(request, 403, "ROADMAP_PLANNER_ANONYMOUS_FORBIDDEN", "Personalized roadmaps require an authenticated learner.")
    except ProfileNotFound:
        return _error(request, 404, "ROADMAP_PLANNER_PROFILE_NOT_FOUND", "Complete a learner profile before planning a roadmap.")
    except RoadmapPlannerError as error:
        retryable = error.category in {"timeout", "provider_unavailable", "provider_rate_limited", "quota_exceeded"}
        status = 503 if retryable else 422
        return _error(request, status, f"ROADMAP_PLANNER_{error.category.upper()}", "The personalized roadmap could not be generated.", retryable)
    except Exception:
        return _error(request, 500, "ROADMAP_PLANNER_INTERNAL_ERROR", "The personalized roadmap could not be generated.", True)
