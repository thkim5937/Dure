from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

from app.api.deps import current_owner, get_collab_service
from app.core.schemas import DataResponse
from app.domain.auth import AuthenticatedOwner
from app.domain.collab_request import (
    MESSAGE_MAX,
    PREFERRED_PERIOD_MAX,
    CollabRequest,
    CollabType,
    RequestSource,
    RequestStatus,
)
from app.domain.collab_request_service import CollabRequestService

router = APIRouter(prefix="/v1/collab-requests", tags=["collab-requests"])

Owner = Annotated[AuthenticatedOwner, Depends(current_owner)]
Service = Annotated[CollabRequestService, Depends(get_collab_service)]
RequestId = Annotated[int, Path(ge=1)]


class CollabRequestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sender_business_id: Annotated[int, Field(strict=True, ge=1)]
    receiver_business_id: Annotated[int, Field(strict=True, ge=1)]
    source: RequestSource
    collaboration_types: Annotated[list[CollabType], Field(min_length=1)]
    preferred_period: Annotated[str, Field(max_length=PREFERRED_PERIOD_MAX)] | None = None
    message: Annotated[str, Field(max_length=MESSAGE_MAX)] | None = None
    match_id: StrictInt | None = None
    post_id: StrictInt | None = None

    @field_validator("collaboration_types")
    @classmethod
    def _no_duplicates(cls, v: list[CollabType]) -> list[CollabType]:
        if len(set(v)) != len(v):
            raise ValueError("collaboration_types must not contain duplicates")
        return v


class EmptyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CollabRequestCreated(BaseModel):
    request_id: int
    status: RequestStatus


class CollabRequestResponded(CollabRequestCreated):
    responded_at: datetime


class CollabRequestAccepted(CollabRequestResponded):
    project_id: int


def _responded(r: CollabRequest) -> dict:
    assert r.responded_at is not None
    return {"request_id": r.id, "status": r.status, "responded_at": r.responded_at}


@router.post("", status_code=201, response_model=DataResponse[CollabRequestCreated])
def create(body: CollabRequestCreate, owner: Owner, service: Service):
    r = service.create(owner.owner_id, **body.model_dump())
    return DataResponse(data=CollabRequestCreated(request_id=r.id, status=r.status))


@router.post("/{id}/accept", response_model=DataResponse[CollabRequestAccepted])
def accept(id: RequestId, owner: Owner, service: Service, body: EmptyBody | None = None):
    r = service.accept(owner.owner_id, id)
    project_id = service.find_project_id(r.id)
    return DataResponse(data=CollabRequestAccepted(**_responded(r), project_id=project_id))


@router.post("/{id}/reject", response_model=DataResponse[CollabRequestResponded])
def reject(id: RequestId, owner: Owner, service: Service):
    return DataResponse(data=CollabRequestResponded(**_responded(service.reject(owner.owner_id, id))))


@router.post("/{id}/cancel", response_model=DataResponse[CollabRequestResponded])
def cancel(id: RequestId, owner: Owner, service: Service):
    return DataResponse(data=CollabRequestResponded(**_responded(service.cancel(owner.owner_id, id))))
