"""Collaboration request state machine. Pure logic: no web or database imports."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum


class DomainError(Exception):
    """Base class for all domain rule violations."""


class InvalidStateTransition(DomainError):
    pass


class NotRecipient(DomainError):
    pass


class NotSender(DomainError):
    pass


class InvalidRequest(DomainError):
    pass


class Forbidden(DomainError):
    """The caller does not own the business they act for."""


class DuplicatePendingRequest(DomainError):
    """A pending request already exists between the two businesses."""


class RequestStatus(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class RequestSource(StrEnum):
    AI_RECOMMENDATION = "ai_recommendation"
    COLLAB_POST = "collab_post"
    PROFILE = "profile"


# Values mirror the DB CHECK constraint on collaboration_types.
class CollabType(StrEnum):
    MUTUAL_PROMOTION = "mutual_promotion"
    JOINT_PRODUCT = "joint_product"
    POP_UP = "pop_up"
    JOINT_EVENT = "joint_event"
    OTHER = "other"


MESSAGE_MAX = 500
PREFERRED_PERIOD_MAX = 50


# Single source of truth: current status -> statuses it may move to.
ALLOWED_TRANSITIONS: dict[RequestStatus, frozenset[RequestStatus]] = {
    RequestStatus.PENDING: frozenset(
        {RequestStatus.ACCEPTED, RequestStatus.REJECTED, RequestStatus.CANCELLED}
    ),
    RequestStatus.ACCEPTED: frozenset(),
    RequestStatus.REJECTED: frozenset(),
    RequestStatus.CANCELLED: frozenset(),
}


@dataclass(frozen=True)
class CollabRequest:
    id: int
    sender_business_id: int
    receiver_business_id: int
    source: RequestSource
    status: RequestStatus
    post_id: int | None = None
    message: str | None = None
    match_id: int | None = None
    collaboration_types: tuple[CollabType, ...] = ()
    preferred_period: str | None = None
    responded_at: datetime | None = None


@dataclass(frozen=True)
class NewCollabRequest:
    """A validated request that has no id yet: the store assigns it."""

    sender_business_id: int
    receiver_business_id: int
    source: RequestSource
    collaboration_types: tuple[CollabType, ...]
    post_id: int | None = None
    message: str | None = None
    match_id: int | None = None
    preferred_period: str | None = None


def draft_request(
    sender_business_id: int,
    receiver_business_id: int,
    source: RequestSource,
    collaboration_types: Sequence[CollabType],
    post_id: int | None = None,
    message: str | None = None,
    match_id: int | None = None,
    preferred_period: str | None = None,
) -> NewCollabRequest:
    if sender_business_id == receiver_business_id:
        raise InvalidRequest("A business cannot send a request to itself")
    if not collaboration_types or len(set(collaboration_types)) != len(collaboration_types):
        raise InvalidRequest("collaboration_types needs at least one value, without duplicates")
    if message is not None and len(message) > MESSAGE_MAX:
        raise InvalidRequest(f"message must be at most {MESSAGE_MAX} characters")
    if preferred_period is not None and len(preferred_period) > PREFERRED_PERIOD_MAX:
        raise InvalidRequest(f"preferred_period must be at most {PREFERRED_PERIOD_MAX} characters")
    if source == RequestSource.COLLAB_POST and post_id is None:
        raise InvalidRequest("COLLAB_POST requests require post_id")
    if source != RequestSource.COLLAB_POST and post_id is not None:
        raise InvalidRequest(f"{source} requests must not have post_id")
    return NewCollabRequest(
        sender_business_id,
        receiver_business_id,
        source,
        tuple(collaboration_types),
        post_id=post_id,
        message=message,
        match_id=match_id,
        preferred_period=preferred_period,
    )


def with_id(id: int, new: NewCollabRequest) -> CollabRequest:
    """The stored form of a new request: pending, no response yet."""
    return CollabRequest(
        id=id,
        sender_business_id=new.sender_business_id,
        receiver_business_id=new.receiver_business_id,
        source=new.source,
        status=RequestStatus.PENDING,
        post_id=new.post_id,
        message=new.message,
        match_id=new.match_id,
        collaboration_types=new.collaboration_types,
        preferred_period=new.preferred_period,
    )


def create_request(
    id: int,
    sender_business_id: int,
    receiver_business_id: int,
    source: RequestSource,
    collaboration_types: Sequence[CollabType],
    post_id: int | None = None,
    message: str | None = None,
    match_id: int | None = None,
    preferred_period: str | None = None,
) -> CollabRequest:
    if isinstance(id, bool) or not isinstance(id, int) or id <= 0:
        raise InvalidRequest("id must be a positive integer")
    return with_id(
        id,
        draft_request(
            sender_business_id,
            receiver_business_id,
            source,
            collaboration_types,
            post_id=post_id,
            message=message,
            match_id=match_id,
            preferred_period=preferred_period,
        ),
    )


def _transition(
    request: CollabRequest, new_status: RequestStatus, now: datetime
) -> CollabRequest:
    if new_status not in ALLOWED_TRANSITIONS[request.status]:
        raise InvalidStateTransition(f"{request.status} -> {new_status} is not allowed")
    return replace(request, status=new_status, responded_at=now)


def _respond(
    request: CollabRequest,
    actor_business_id: int,
    new_status: RequestStatus,
    now: datetime,
) -> CollabRequest:
    if actor_business_id != request.receiver_business_id:
        raise NotRecipient("Only the receiver may respond to a request")
    return _transition(request, new_status, now)


def accept(request: CollabRequest, actor_business_id: int, now: datetime) -> CollabRequest:
    return _respond(request, actor_business_id, RequestStatus.ACCEPTED, now)


def reject(request: CollabRequest, actor_business_id: int, now: datetime) -> CollabRequest:
    return _respond(request, actor_business_id, RequestStatus.REJECTED, now)


def cancel(request: CollabRequest, actor_business_id: int, now: datetime) -> CollabRequest:
    if actor_business_id != request.sender_business_id:
        raise NotSender("Only the sender may cancel a request")
    return _transition(request, RequestStatus.CANCELLED, now)
