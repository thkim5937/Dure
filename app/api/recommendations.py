from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel

from app.api.deps import (
    get_business_access_reader,
    get_recommendation_store,
    verified_business,
)
from app.core.errors import AppError, ErrorCode
from app.core.schemas import DataResponse
from app.domain.repositories import BusinessAccessReader
from app.infra.memory.recommendation_store import InMemoryRecommendationStore

router = APIRouter(tags=["recommendations"])

BusinessId = Annotated[int, Query(ge=1)]
Store = Annotated[InMemoryRecommendationStore, Depends(get_recommendation_store)]
Guard = Depends(verified_business)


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
def generate(business_id: BusinessId, store: Store, _=Guard):
    return DataResponse(data=store.generate(business_id))


@router.get("/v1/recommendations", response_model=DataResponse[RecommendationSnapshot])
def latest(business_id: BusinessId, store: Store, _=Guard):
    return DataResponse(data=store.latest(business_id))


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
