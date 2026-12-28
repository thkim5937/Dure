"""Admin review of business applications (E-05..E-07). Pure logic: no web or database imports."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Protocol

Decision = Literal["approved", "rejected"]


@dataclass(frozen=True)
class PendingVerification:
    # repr=False: the number and the name must never reach a log line through repr()
    business_id: int
    business_name: str | None
    business_number: str = field(repr=False)
    representative_name: str = field(repr=False)
    applied_at: datetime
    attempt_count: int


@dataclass(frozen=True)
class DecisionOk:
    decided_at: datetime


@dataclass(frozen=True)
class DecisionNotFound:
    pass


@dataclass(frozen=True)
class DecisionInvalidState:
    pass


DecisionResult = DecisionOk | DecisionNotFound | DecisionInvalidState


class AdminVerificationRepository(Protocol):
    def is_staff(self, user_id: str) -> bool:
        """True when the user is listed in staff_accounts."""
        ...

    def list_pending(self) -> list[PendingVerification]:
        """Pending applications, oldest applied_at first (tie: business_id)."""
        ...

    def decide(self, business_id: int, admin_id: str, decision: Decision, reason: str | None) -> DecisionResult:
        """Decide one pending application atomically.

        not_found: no such business. invalid_state: not pending, or no open verification row.
        Raises AppError(INTERNAL_ERROR) when the store fails or answers unexpectedly.
        """
        ...
