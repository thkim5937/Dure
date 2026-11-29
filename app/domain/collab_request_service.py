"""Collaboration request use cases. Pure logic over ports: no web or database imports."""

from collections.abc import Callable, Sequence
from datetime import UTC, datetime

from app.core.errors import AppError, ErrorCode
from app.domain import collab_request as cr
from app.domain.collab_request import (
    CollabRequest,
    CollabType,
    DuplicatePendingRequest,
    Forbidden,
    InvalidRequest,
    InvalidStateTransition,
    RequestSource,
    RequestStatus,
)
from app.domain.repositories import (
    VERIFIED,
    BusinessAccessReader,
    BusinessOwnership,
    CandidateReader,
    CollabRequestRepository,
    NotFoundInRepository,
    RecommendationSnapshotRepository,
)

Clock = Callable[[], datetime]  # must return an aware UTC datetime


def utc_now() -> datetime:
    return datetime.now(UTC)


class CollabRequestService:
    def __init__(
        self,
        repo: CollabRequestRepository,
        ownership: BusinessOwnership,
        access: BusinessAccessReader,
        snapshots: RecommendationSnapshotRepository,
        candidates: CandidateReader,
        clock: Clock = utc_now,
    ) -> None:
        self._repo = repo
        self._ownership = ownership
        self._access = access
        self._snapshots = snapshots
        self._candidates = candidates
        self._clock = clock

    def create(
        self,
        owner_id: str,
        sender_business_id: int,
        receiver_business_id: int,
        source: RequestSource,
        collaboration_types: Sequence[CollabType],
        match_id: int | None = None,
        post_id: int | None = None,
        message: str | None = None,
        preferred_period: str | None = None,
    ) -> CollabRequest:
        # PRD BR-REQ-24 / D-73 check order; each step runs only after the previous one passed.
        if sender_business_id == receiver_business_id:
            raise InvalidRequest("A business cannot send a request to itself")
        self._require_owner(owner_id, sender_business_id)
        sender = self._access.get_business_access(sender_business_id)
        if sender is None or sender.verification_status != VERIFIED:
            raise AppError(ErrorCode.BUSINESS_NOT_VERIFIED, "Business is not verified.")
        receiver = self._access.get_business_access(receiver_business_id)
        if receiver is None or receiver.verification_status != VERIFIED:
            raise AppError(ErrorCode.NOT_FOUND, "Business not found.")
        if self._ownership.owns(owner_id, receiver_business_id):
            raise InvalidRequest("Both businesses belong to the same owner")
        self._check_source(source, sender_business_id, receiver_business_id, match_id, post_id)
        draft = cr.draft_request(
            sender_business_id,
            receiver_business_id,
            source,
            collaboration_types,
            post_id=post_id,
            message=message,
            match_id=match_id,
            preferred_period=preferred_period,
        )
        self._check_no_conflict(sender_business_id, receiver_business_id)
        return self._repo.create(draft)

    def accept(self, owner_id: str, request_id: int) -> CollabRequest:
        return self.accept_with_project(owner_id, request_id)[0]

    def accept_with_project(self, owner_id: str, request_id: int) -> tuple[CollabRequest, int]:
        """Accept a pending request; returns it with its project id (made by the DB trigger).

        service_role bypasses the DB guard trigger, so the pending-only check is the
        conditional `transition` below: a double or racing accept succeeds only once.
        """
        request = self._load(request_id)
        self._require_owner(owner_id, request.receiver_business_id)
        receiver = self._access.get_business_access(request.receiver_business_id)
        if receiver is None or receiver.verification_status != VERIFIED:
            raise AppError(ErrorCode.BUSINESS_NOT_VERIFIED, "Business is not verified.")
        updated = self._repo.transition(
            request_id, RequestStatus.PENDING, RequestStatus.ACCEPTED, responded_at=self._clock()
        )
        if updated is None:
            self._load(request_id)  # vanished meanwhile -> 404
            raise InvalidStateTransition("Request is no longer pending")
        project_id = self._repo.find_project_id(request_id)
        if project_id is None:
            raise AppError(ErrorCode.INTERNAL_ERROR, "Internal server error.")
        return updated, project_id

    def reject(self, owner_id: str, request_id: int) -> CollabRequest:
        return self._respond(owner_id, request_id, cr.reject)

    def cancel(self, owner_id: str, request_id: int) -> CollabRequest:
        request = self._load(request_id)
        self._require_owner(owner_id, request.sender_business_id)
        # contract v0.3.0 E-16 returns responded_at, so cancel keeps the transition time
        return self._save(cr.cancel(request, request.sender_business_id, self._clock()))

    def find_project_id(self, request_id: int) -> int | None:
        return self._repo.find_project_id(request_id)

    def _check_source(
        self, source: RequestSource, sender: int, receiver: int, match_id: int | None, post_id: int | None
    ) -> None:
        if source == RequestSource.AI_RECOMMENDATION:
            snapshot = self._snapshots.latest(sender)
            ok = (
                match_id is not None
                and post_id is None
                and snapshot is not None
                and any(e.match_id == match_id and e.business_id == receiver for e in snapshot.entries)
            )
            if not ok:
                raise InvalidRequest("match_id must come from the latest recommendation for this receiver")
        elif source == RequestSource.COLLAB_POST:
            if match_id is not None:
                raise InvalidRequest("COLLAB_POST requests must not have match_id")
        elif match_id is not None or post_id is not None:
            raise InvalidRequest("PROFILE requests must not have match_id or post_id")

    def _check_no_conflict(self, sender: int, receiver: int) -> None:
        if self._repo.get_pending_between(sender, receiver):
            raise DuplicatePendingRequest("A pending request already exists between these businesses")
        _, history = self._candidates.load_candidates(sender)
        pair = history.get(receiver)
        if pair is not None and pair.project_status == "in_progress":
            raise DuplicatePendingRequest("An in-progress collaboration already exists between these businesses")

    def _respond(self, owner_id: str, request_id: int, action) -> CollabRequest:
        request = self._load(request_id)
        self._require_owner(owner_id, request.receiver_business_id)
        return self._save(action(request, request.receiver_business_id, self._clock()))

    def _load(self, request_id: int) -> CollabRequest:
        request = self._repo.get(request_id)
        if request is None:
            raise NotFoundInRepository(request_id)
        return request

    def _require_owner(self, owner_id: str, business_id: int) -> None:
        if not self._ownership.owns(owner_id, business_id):
            raise Forbidden("You do not own the business for this action")

    def _save(self, request: CollabRequest) -> CollabRequest:
        self._repo.update(request)
        return request
