from collections.abc import Callable
from datetime import date, datetime, timedelta

from app.domain.business_registration import (
    DuplicateBusinessNumber,
    NewBusinessApplication,
    ReapplyResult,
)
from app.domain.collab_request_service import utc_now
from app.domain.repositories import BusinessAccess

LIMIT = 5
WINDOW = timedelta(minutes=10)
FIRST_ID = 1001


class InMemoryBusinessRegistrationRepository:
    """Also a BusinessAccessReader, so the guards see new (pending) businesses."""

    def __init__(self, clock: Callable[[], datetime] = utc_now) -> None:
        self._clock = clock
        self._windows: dict[str, tuple[datetime, int]] = {}  # user -> (window start, attempts used)
        self._numbers: dict[str, int] = {}  # business number -> business id
        self._businesses: dict[int, BusinessAccess] = {}
        self._next_id = FIRST_ID

    def allow_attempt(self, user_id: str) -> bool:
        now = self._clock()
        start, used = self._windows.get(user_id, (now, 0))
        if now - start >= WINDOW:  # fixed window: restarts 10 minutes after it began
            start, used = now, 0
        if used >= LIMIT:
            self._windows[user_id] = (start, used)
            return False
        self._windows[user_id] = (start, used + 1)
        return True

    def register(self, owner_id: str, application: NewBusinessApplication) -> int:
        if application.business_number in self._numbers:
            raise DuplicateBusinessNumber from None
        business_id, self._next_id = self._next_id, self._next_id + 1
        self._numbers[application.business_number] = business_id
        self._businesses[business_id] = BusinessAccess(owner_id, "pending")
        return business_id

    def reapply(
        self,
        business_id: int,
        owner_id: str,
        business_number: str,
        representative_name: str,
        opening_date: date | None,
    ) -> ReapplyResult:
        access = self._businesses.get(business_id)
        if access is None:
            return "not_found"
        if access.owner_id != owner_id:
            return "forbidden"
        if access.verification_status != "rejected":
            return "invalid_state"
        if self._numbers.get(business_number, business_id) != business_id:
            raise DuplicateBusinessNumber from None
        self._numbers = {n: i for n, i in self._numbers.items() if i != business_id}
        self._numbers[business_number] = business_id
        self._businesses[business_id] = BusinessAccess(owner_id, "pending")
        return "ok"

    def get_business_access(self, business_id: int) -> BusinessAccess | None:
        return self._businesses.get(business_id)
