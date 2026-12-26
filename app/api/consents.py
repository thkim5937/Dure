from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.api.deps import current_user, get_consent_repository
from app.core.schemas import DataResponse
from app.domain.auth import AuthenticatedOwner
from app.domain.consents import ConsentItem, ConsentRepository, ConsentType

router = APIRouter(tags=["business-profile"])


class ConsentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: ConsentType
    accepted: Annotated[bool, Field(strict=True)]
    version: Annotated[str, Field(min_length=1, max_length=32)] = "1"  # assumption: the text version shown


class ConsentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    consents: Annotated[list[ConsentIn], Field(min_length=1)]

    @model_validator(mode="after")
    def _one_per_type(self) -> "ConsentRequest":
        types = [c.type for c in self.consents]
        if len(types) != len(set(types)):
            raise ValueError("each consent type may appear once")
        return self


class ConsentOut(BaseModel):
    type: ConsentType
    accepted: bool
    version: str
    recorded_at: datetime


class ConsentsRecorded(BaseModel):
    consents: list[ConsentOut]


@router.post("/v1/me/consents", response_model=DataResponse[ConsentsRecorded])
def record_consents(
    body: ConsentRequest,
    user: Annotated[AuthenticatedOwner, Depends(current_user)],
    repo: Annotated[ConsentRepository, Depends(get_consent_repository)],
):
    items = [ConsentItem(c.type, c.accepted, c.version) for c in body.consents]
    recorded = repo.record(user.owner_id, items)  # user id comes from the token only
    return DataResponse(data=ConsentsRecorded(consents=[ConsentOut(**vars(r)) for r in recorded]))
