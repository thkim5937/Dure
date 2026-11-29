"""Repository interfaces for the domain layer. No infra, web or DB imports."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.domain.collab_request import (
    CollabRequest,
    DomainError,
    NewCollabRequest,
    RequestStatus,
)
from app.domain.recommendation_v12 import PairHistory, ShopProfile


class AlreadyExists(DomainError):
    pass


class NotFoundInRepository(DomainError):
    pass


class CollabRequestRepository(Protocol):
    def create(self, new: NewCollabRequest) -> CollabRequest:
        """Store a new pending request; the store assigns its id and returns the stored entity."""
        ...

    def add(self, request: CollabRequest) -> None:
        """Store a request under its own id (seeding/import). Raises AlreadyExists if the id is taken."""
        ...

    def get(self, request_id: int) -> CollabRequest | None: ...

    def update(self, request: CollabRequest) -> None:
        """Replace an existing request. Raises NotFoundInRepository if unknown."""
        ...

    def transition(
        self,
        request_id: int,
        from_status: RequestStatus,
        to_status: RequestStatus,
        responded_at: datetime,
    ) -> CollabRequest | None:
        """Move from_status -> to_status in one step. None if no row matched (unknown id or status changed)."""
        ...

    def find_project_id(self, request_id: int) -> int | None:
        """The project created when the request was accepted, or None."""
        ...

    def list_sent(self, business_id: int) -> list[CollabRequest]:
        """Requests sent by business_id, in insertion order."""
        ...

    def list_received(self, business_id: int) -> list[CollabRequest]:
        """Requests received by business_id, in insertion order."""
        ...

    def get_pending_between(
        self, business_a_id: int, business_b_id: int
    ) -> CollabRequest | None:
        """The pending request between the two businesses in either direction, or None."""
        ...


class BusinessOwnership(Protocol):
    def owns(self, owner_id: str, business_id: int) -> bool: ...


@dataclass(frozen=True)
class BusinessAccess:
    owner_id: str
    verification_status: str


class BusinessAccessReader(Protocol):
    def get_business_access(self, business_id: int) -> BusinessAccess | None:
        """Owner and verification status, or None if the business does not exist."""
        ...


class CandidateReader(Protocol):
    def load_profile(self, business_id: int) -> ShopProfile | None:
        """The business as a ShopProfile (any verification status), or None if unknown."""
        ...

    def load_candidates(self, searcher_id: int) -> tuple[list[ShopProfile], dict[int, PairHistory]]:
        """Verified businesses other than the searcher, plus history for those with any."""
        ...
