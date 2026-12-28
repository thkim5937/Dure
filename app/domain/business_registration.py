"""Business application (E-03) and re-application (E-04). Pure logic: no web or database imports."""

from dataclasses import dataclass, field
from datetime import date
from typing import Literal, Protocol

from app.domain.collab_request import DomainError


class DuplicateBusinessNumber(DomainError):
    """The business number is already registered."""


ReapplyResult = Literal["ok", "not_found", "forbidden", "invalid_state"]


@dataclass(frozen=True)
class NewBusinessApplication:
    # repr=False: the number and the name must never reach a log line through repr()
    business_number: str = field(repr=False)
    representative_name: str = field(repr=False)
    business_name: str
    category: str
    opening_date: date | None = None


class BusinessRegistrationRepository(Protocol):
    def allow_attempt(self, user_id: str) -> bool:
        """Count one attempt for the user; False when the limit (5 per 10 minutes) is used up."""
        ...

    def register(self, owner_id: str, application: NewBusinessApplication) -> int:
        """Save the business (pending) with its first verification row; returns the new business id.

        Raises DuplicateBusinessNumber, or AppError(INTERNAL_ERROR) when the store fails.
        """
        ...

    def reapply(
        self,
        business_id: int,
        owner_id: str,
        business_number: str,
        representative_name: str,
        opening_date: date | None,
    ) -> ReapplyResult:
        """Atomically: rejected -> pending with the new details and a new verification row.

        Raises DuplicateBusinessNumber, or AppError(INTERNAL_ERROR) when the store fails.
        """
        ...
