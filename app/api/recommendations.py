from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel

from app.api.deps import (
    get_business_access_reader,
    get_candidate_reader,
    get_clock,
    get_recommendation_store,
    get_snapshot_repository,
    verified_business,
)
from app.core.errors import AppError, ErrorCode
from app.core.schemas import DataResponse
from app.domain.recommendation_v12 import recommend
from app.domain.repositories import (
    BusinessAccessReader,
    CandidateReader,
    RecommendationSnapshotRepository,
)
from app.infra.memory.recommendation_store import InMemoryRecommendationStore

router = APIRouter(tags=["recommendations"])

BusinessId = Annotated[int, Query(ge=1)]
Store = Annotated[InMemoryRecommendationStore, Depends(get_recommendation_store)]
Guard = Depends(verified_business)
MODEL_VERSION = "v1.2"


class RecommendationItem(BaseModel):
    rank: int
    business_id: int
    business_name: str
    category: str
    district: str | None
    photo_url: str | None
    reason_codes: list[str]
    has_open_post: bool
    past_collaboration: bool
    match_id: int


class RecommendationSnapshot(BaseModel):
    snapshot_id: str
    created_at: datetime
    empty_reason: Literal["no_list_yet", "profile_incomplete", "no_eligible_candidates"] | None
    missing_fields: list[str]
    items: list[RecommendationItem]


class MatchReasons(BaseModel):
    reason_codes: list[str]


@router.post("/v1/recommendations", response_model=DataResponse[RecommendationSnapshot])
def generate(
    business_id: BusinessId,
    reader: Annotated[CandidateReader, Depends(get_candidate_reader)],
    snapshots: Annotated[RecommendationSnapshotRepository, Depends(get_snapshot_repository)],
    clock: Annotated[Callable[[], datetime], Depends(get_clock)],
    _=Guard,
):
    subject = reader.load_profile(business_id)
    if subject is None:
        raise AppError(ErrorCode.NOT_FOUND, "Business not found.")
    candidates, history = reader.load_candidates(business_id)
    result = recommend(subject, candidates, history)
    if not result.items:  # empty lists are never stored (save() raises on zero items)
        return DataResponse(
            data=RecommendationSnapshot(
                snapshot_id="",
                created_at=clock(),
                empty_reason=result.empty_reason,
                missing_fields=list(result.missing_fields),
                items=[],
            )
        )
    snap = snapshots.save(business_id, result.items, MODEL_VERSION)
    return DataResponse(data=_snapshot_response(snap, reader, candidates))


def _snapshot_response(snap, reader: CandidateReader, candidates) -> RecommendationSnapshot:
    profiles = {c.id: c for c in candidates}
    cards = reader.load_cards([e.business_id for e in snap.entries])
    items = [
        RecommendationItem(
            rank=e.rank,
            business_id=e.business_id,
            business_name=cards[e.business_id].name,
            category=profiles[e.business_id].category,
            district=profiles[e.business_id].district or None,
            photo_url=cards[e.business_id].photo_url,
            reason_codes=list(e.reason_codes),
            has_open_post=profiles[e.business_id].open_post,
            past_collaboration=e.past_collaboration,
            match_id=e.match_id,
        )
        for e in snap.entries
    ]
    return RecommendationSnapshot(
        snapshot_id=snap.list_id,
        created_at=snap.created_at,
        empty_reason=None,
        missing_fields=[],
        items=items,
    )


@router.get("/v1/recommendations", response_model=DataResponse[RecommendationSnapshot])
def latest(
    business_id: BusinessId,
    reader: Annotated[CandidateReader, Depends(get_candidate_reader)],
    snapshots: Annotated[RecommendationSnapshotRepository, Depends(get_snapshot_repository)],
    clock: Annotated[Callable[[], datetime], Depends(get_clock)],
    _=Guard,
):
    snap = snapshots.latest(business_id)
    if snap is None:
        return DataResponse(
            data=RecommendationSnapshot(
                snapshot_id="", created_at=clock(), empty_reason="no_list_yet", missing_fields=[], items=[]
            )
        )
    candidates, _history = reader.load_candidates(business_id)
    return DataResponse(data=_snapshot_response(snap, reader, candidates))


@router.get("/v1/businesses/{id}/match-reasons", response_model=DataResponse[MatchReasons])
def match_reasons(
    id: Annotated[int, Path(ge=1)],
    business_id: BusinessId,
    store: Store,
    reader: Annotated[BusinessAccessReader, Depends(get_business_access_reader)],
    _=Guard,
):
    if reader.get_business_access(id) is None:
        raise AppError(ErrorCode.NOT_FOUND, "Business not found.")
    return DataResponse(data=MatchReasons(reason_codes=store.reasons(business_id, id)))
