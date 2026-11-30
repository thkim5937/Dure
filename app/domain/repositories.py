"""Repository interfaces for the domain layer. No infra, web or DB imports."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Protocol

from app.domain.collab_request import (
    CollabRequest,
    DomainError,
    NewCollabRequest,
    RequestStatus,
)
from app.domain.recommendation_v12 import PairHistory, RecommendationItem, ShopProfile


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


VERIFIED = "verified"  # BusinessAccess.verification_status of a verified business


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

    def load_cards(self, business_ids: Sequence[int]) -> dict[int, "BusinessCard"]:
        """Display info for the given businesses; unknown ids are absent."""
        ...


@dataclass(frozen=True)
class BusinessCard:
    name: str
    photo_url: str | None


@dataclass(frozen=True)
class SnapshotEntry:
    match_id: int
    business_id: int
    rank: int  # 1-based
    score: Decimal  # 4 places
    reason_codes: tuple[str, ...]
    past_collaboration: bool


@dataclass(frozen=True)
class Snapshot:
    list_id: str
    created_at: datetime
    entries: tuple[SnapshotEntry, ...]  # rank order


def score4(item: RecommendationItem) -> Decimal:
    return Decimal(repr(item.internal.score4)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


class RecommendationSnapshotRepository(Protocol):
    def save(self, searcher_id: int, items: Sequence[RecommendationItem], model_version: str) -> Snapshot:
        """Store items (already in rank order) as one list. Raises ValueError on zero items."""
        ...

    def latest(self, searcher_id: int) -> Snapshot | None:
        """The searcher's most recently saved list, or None."""
        ...


@dataclass(frozen=True)
class NewIdea:
    title: str
    idea_text: str


@dataclass(frozen=True)
class Idea:
    id: int
    request_id: int
    title: str
    idea_text: str
    is_selected: bool


@dataclass(frozen=True)
class NewPost:
    title: str
    marketing_copy: str
    hashtags: tuple[str, ...]


@dataclass(frozen=True)
class Post:
    id: int
    request_id: int
    title: str
    marketing_copy: str
    hashtags: tuple[str, ...]


class CollabContentRepository(Protocol):
    def add_ideas(self, request_id: int, ideas: Sequence[NewIdea], ai_metadata: Mapping[str, Any] | None) -> list[Idea]:
        """Store ideas in one bulk insert (existing ideas are kept); the store assigns ids."""
        ...

    def list_ideas(self, request_id: int) -> list[Idea]:
        """The request's ideas ordered by created_at then id."""
        ...

    def select_idea(self, request_id: int, idea_id: int) -> Idea | None:
        """None (and nothing changed) if idea_id is not an idea of request_id; else it becomes the only selected one."""
        ...

    def selected_idea(self, request_id: int) -> Idea | None: ...

    def add_post(
        self, request_id: int, post: NewPost, ai_metadata: Mapping[str, Any] | None, asset_format: str = "post"
    ) -> Post: ...


# BR-REQ-32: the project stage only moves up, in this order.
STAGE_ORDER = ("planning", "idea_ready", "content_ready", "running", "completed")
ADVANCE_TARGETS = ("idea_ready", "content_ready")


@dataclass(frozen=True)
class Project:
    id: int
    request_id: int
    status: str
    stage: str


class CollabProjectRepository(Protocol):
    def get_by_request(self, request_id: int) -> Project | None: ...

    def advance_stage(self, request_id: int, target: str) -> Project | None:
        """Raise the stage to target, never lower it. The current project if already at/above target;
        None if no project. ValueError unless target is idea_ready or content_ready."""
        ...
