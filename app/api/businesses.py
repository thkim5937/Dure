from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.api.deps import current_user, get_business_registration_repository
from app.core.errors import AppError, ErrorCode
from app.core.schemas import DataResponse
from app.domain.auth import AuthenticatedOwner
from app.domain.business_registration import (
    BusinessRegistrationRepository,
    DuplicateBusinessNumber,
    NewBusinessApplication,
)
from app.domain.catalog import BUSINESS_CATEGORIES

router = APIRouter(tags=["business-profile"])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class BusinessRegistrationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    business_number: Annotated[str, Field(pattern=r"^[0-9]{10}$")]
    representative_name: Name
    business_name: Name = "(\ubbf8\uc785\ub825)"  # "not entered"
    category: Literal[*BUSINESS_CATEGORIES] = "other"
    opening_date: date | None = None


class BusinessRegistered(BaseModel):
    business_id: int
    verification_status: Literal["pending"]


@router.post("/v1/businesses", status_code=201, response_model=DataResponse[BusinessRegistered])
def register_business(
    body: BusinessRegistrationCreate,
    user: Annotated[AuthenticatedOwner, Depends(current_user)],
    repo: Annotated[BusinessRegistrationRepository, Depends(get_business_registration_repository)],
):
    # Any signed-in user; the owner is the token's, never the body's. The number and the name are never logged.
    if not repo.allow_attempt(user.owner_id):
        raise AppError(ErrorCode.RATE_LIMITED, "Too many attempts. Try again later.")
    try:
        business_id = repo.register(user.owner_id, NewBusinessApplication(**body.model_dump()))
    except DuplicateBusinessNumber:
        raise AppError(ErrorCode.BUSINESS_NUMBER_DUPLICATE, "Business number is already registered.") from None
    return DataResponse(data=BusinessRegistered(business_id=business_id, verification_status="pending"))
