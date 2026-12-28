from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel, ConfigDict, StringConstraints

from app.api.deps import get_admin_verification_repository, require_staff
from app.core.errors import AppError, ErrorCode
from app.core.schemas import DataResponse
from app.domain.admin_verification import (
    AdminVerificationRepository,
    DecisionInvalidState,
    DecisionNotFound,
    DecisionOk,
    DecisionResult,
)
from app.domain.auth import AuthenticatedOwner

router = APIRouter(prefix="/v1/admin/business-verifications", tags=["admin"])

BusinessId = Annotated[int, Path(ge=1, le=2**63 - 1)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class AdminBusinessVerification(BaseModel):
    business_id: int
    business_name: str | None
    business_number: str
    representative_name: str
    applied_at: datetime
    attempt_count: int


class AdminApproved(BaseModel):
    verification_status: Literal["verified"]
    verified_at: datetime


class AdminRejected(BaseModel):
    verification_status: Literal["rejected"]


class AdminRejectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Reason


def _ok(result: DecisionResult) -> DecisionOk:
    if isinstance(result, DecisionNotFound):
        raise AppError(ErrorCode.NOT_FOUND, "Business not found.")
    if isinstance(result, DecisionInvalidState):
        raise AppError(ErrorCode.REQUEST_INVALID_STATE, "Business is not pending verification.")
    return result


@router.get("", response_model=DataResponse[list[AdminBusinessVerification]])
def list_pending(
    _: Annotated[AuthenticatedOwner, Depends(require_staff)],
    repo: Annotated[AdminVerificationRepository, Depends(get_admin_verification_repository)],
):
    # business_number and representative_name are returned here and nowhere else; never logged.
    return DataResponse(data=[AdminBusinessVerification(**vars(r)) for r in repo.list_pending()])


@router.post("/{id}/approve", response_model=DataResponse[AdminApproved])
def approve(
    id: BusinessId,
    admin: Annotated[AuthenticatedOwner, Depends(require_staff)],
    repo: Annotated[AdminVerificationRepository, Depends(get_admin_verification_repository)],
):
    ok = _ok(repo.decide(id, admin.owner_id, "approved", None))
    return DataResponse(data=AdminApproved(verification_status="verified", verified_at=ok.decided_at))


@router.post("/{id}/reject", response_model=DataResponse[AdminRejected])
def reject(
    id: BusinessId,
    body: AdminRejectRequest,
    admin: Annotated[AuthenticatedOwner, Depends(require_staff)],
    repo: Annotated[AdminVerificationRepository, Depends(get_admin_verification_repository)],
):
    _ok(repo.decide(id, admin.owner_id, "rejected", body.reason))
    return DataResponse(data=AdminRejected(verification_status="rejected"))
