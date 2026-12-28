from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.api.deps import (
    current_user,
    get_business_access_reader,
    get_business_registration_repository,
)
from app.core.errors import AppError, ErrorCode
from app.core.schemas import DataResponse
from app.domain.auth import AuthenticatedOwner
from app.domain.business_registration import (
    BusinessRegistrationRepository,
    DuplicateBusinessNumber,
    NewBusinessApplication,
)
from app.domain.catalog import BUSINESS_CATEGORIES
from app.domain.repositories import BusinessAccessReader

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
        raise AppError(
            ErrorCode.BUSINESS_NUMBER_DUPLICATE, "Business number is already registered."
        ) from None
    return DataResponse(
        data=BusinessRegistered(business_id=business_id, verification_status="pending")
    )


class BusinessReapply(BaseModel):
    model_config = ConfigDict(extra="forbid")

    business_number: Annotated[str, Field(pattern=r"^[0-9]{10}$")]
    representative_name: Name
    opening_date: date | None = None


class VerificationPending(BaseModel):
    verification_status: Literal["pending"]


@router.post(
    "/v1/businesses/{business_id}/verification", response_model=DataResponse[VerificationPending]
)
def reapply_business(
    business_id: Annotated[int, Path(ge=1, le=2**63 - 1)],
    body: BusinessReapply,
    user: Annotated[AuthenticatedOwner, Depends(current_user)],
    reader: Annotated[BusinessAccessReader, Depends(get_business_access_reader)],
    repo: Annotated[BusinessRegistrationRepository, Depends(get_business_registration_repository)],
):
    # Order: token -> exists (404) -> owner (403) -> rejected (409) -> rate limit (429) -> save. Never log the number or name.
    access = reader.get_business_access(business_id)
    if access is None:
        raise AppError(ErrorCode.NOT_FOUND, "Business not found.")
    if access.owner_id != user.owner_id:
        raise AppError(ErrorCode.AUTH_FORBIDDEN, "Not your business.")
    if access.verification_status != "rejected":
        raise AppError(ErrorCode.REQUEST_INVALID_STATE, "Business is not rejected.")
    if not repo.allow_attempt(user.owner_id):
        raise AppError(ErrorCode.RATE_LIMITED, "Too many attempts. Try again later.")
    try:
        result = repo.reapply(
            business_id,
            user.owner_id,
            body.business_number,
            body.representative_name,
            body.opening_date,
        )
    except DuplicateBusinessNumber:
        raise AppError(
            ErrorCode.BUSINESS_NUMBER_DUPLICATE, "Business number is already registered."
        ) from None
    # The reader check above can race with a concurrent change; the repository result is authoritative.
    if result == "not_found":
        raise AppError(ErrorCode.NOT_FOUND, "Business not found.")
    if result == "forbidden":
        raise AppError(ErrorCode.AUTH_FORBIDDEN, "Not your business.")
    if result == "invalid_state":
        raise AppError(ErrorCode.REQUEST_INVALID_STATE, "Business is not rejected.")
    return DataResponse(data=VerificationPending(verification_status="pending"))
