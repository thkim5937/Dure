from dataclasses import replace
from datetime import datetime

from app.domain.collab_request import CollabRequest, NewCollabRequest, RequestStatus, with_id
from app.domain.repositories import AlreadyExists, NotFoundInRepository
from app.infra.memory.project_repository import InMemoryCollabProjectRepository


class InMemoryCollabRequestRepository:
    def __init__(self, projects: InMemoryCollabProjectRepository | None = None) -> None:
        self._items: dict[int, CollabRequest] = {}  # dict keeps insertion order
        self._projects = projects or InMemoryCollabProjectRepository()  # shared with get_collab_project_repository()
        self._next_id = 1  # first assigned id; add() with a higher id moves it past that id

    def create(self, new: NewCollabRequest) -> CollabRequest:
        request = with_id(self._next_id, new)
        self.add(request)
        return request

    def add(self, request: CollabRequest) -> None:
        if request.id in self._items:
            raise AlreadyExists(request.id)
        self._items[request.id] = request
        self._next_id = max(self._next_id, request.id + 1)

    def get(self, request_id: int) -> CollabRequest | None:
        return self._items.get(request_id)

    def update(self, request: CollabRequest) -> None:
        if request.id not in self._items:
            raise NotFoundInRepository(request.id)
        self._store(request)

    def _store(self, request: CollabRequest) -> None:
        self._items[request.id] = request  # same key: position preserved
        # emulates the DB trigger: accepting a request creates its project
        if request.status == RequestStatus.ACCEPTED:
            self._projects.ensure(request.id)

    def transition(
        self,
        request_id: int,
        from_status: RequestStatus,
        to_status: RequestStatus,
        responded_at: datetime,
    ) -> CollabRequest | None:
        current = self._items.get(request_id)
        if current is None or current.status != from_status:
            return None
        updated = replace(current, status=to_status, responded_at=responded_at)
        self._store(updated)
        return updated

    def find_project_id(self, request_id: int) -> int | None:
        project = self._projects.get_by_request(request_id)
        return None if project is None else project.id

    def list_sent(self, business_id: int) -> list[CollabRequest]:
        return [r for r in self._items.values() if r.sender_business_id == business_id]

    def list_received(self, business_id: int) -> list[CollabRequest]:
        return [r for r in self._items.values() if r.receiver_business_id == business_id]

    def get_pending_between(
        self, business_a_id: int, business_b_id: int
    ) -> CollabRequest | None:
        pair = {business_a_id, business_b_id}
        for r in self._items.values():
            if r.status == RequestStatus.PENDING and {
                r.sender_business_id,
                r.receiver_business_id,
            } == pair:
                return r
        return None
