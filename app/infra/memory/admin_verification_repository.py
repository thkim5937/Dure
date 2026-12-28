from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime

from app.domain.admin_verification import (
    Decision,
    DecisionInvalidState,
    DecisionNotFound,
    DecisionOk,
    DecisionResult,
    PendingVerification,
)
from app.domain.collab_request_service import utc_now


@dataclass
class _Business:
    name: str | None
    number: str
    representative: str
    status: str
    applied_at: datetime | None  # None: no open verification row
    attempt_count: int
    reject_reason: str | None = None


class InMemoryAdminVerificationRepository:
    def __init__(self, staff: Iterable[str] = (), clock: Callable[[], datetime] = utc_now) -> None:
        self._staff = set(staff)
        self._clock = clock
        self._businesses: dict[int, _Business] = {}

    def add_business(
        self,
        business_id: int,
        business_name: str | None,
        business_number: str,
        representative_name: str | None,
        applied_at: datetime | None,
        attempt_count: int = 1,
        status: str = "pending",
    ) -> None:
        self._businesses[business_id] = _Business(
            business_name, business_number, representative_name or "", status, applied_at, attempt_count
        )

    def status_of(self, business_id: int) -> str:
        return self._businesses[business_id].status

    def is_staff(self, user_id: str) -> bool:
        return user_id in self._staff

    def list_pending(self) -> list[PendingVerification]:
        rows = [
            PendingVerification(i, b.name, b.number, b.representative, b.applied_at, b.attempt_count)
            for i, b in self._businesses.items()
            if b.status == "pending" and b.applied_at is not None
        ]
        return sorted(rows, key=lambda r: (r.applied_at, r.business_id))

    def decide(self, business_id: int, admin_id: str, decision: Decision, reason: str | None) -> DecisionResult:
        b = self._businesses.get(business_id)
        if b is None:
            return DecisionNotFound()
        if b.status != "pending" or b.applied_at is None:
            return DecisionInvalidState()
        b.applied_at = None  # the open row is now decided
        b.status = "verified" if decision == "approved" else "rejected"
        b.reject_reason = reason if decision == "rejected" else None
        return DecisionOk(self._clock())
