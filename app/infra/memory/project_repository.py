from itertools import count

from app.domain.repositories import ADVANCE_TARGETS, STAGE_ORDER, Project


class InMemoryCollabProjectRepository:
    def __init__(self) -> None:
        self._ids = count(1)
        self._by_request: dict[int, Project] = {}

    def seed(self, request_id: int, stage: str = "planning", status: str = "in_progress") -> Project:
        """Test/demo helper: the project that acceptance would have created."""
        project = Project(next(self._ids), request_id, status, stage)
        self._by_request[request_id] = project
        return project

    def ensure(self, request_id: int) -> Project:
        """Idempotent: the project the DB trigger nook_begin_collab_on_acceptance creates, one per request."""
        return self._by_request.get(request_id) or self.seed(request_id)

    def get_by_request(self, request_id: int) -> Project | None:
        return self._by_request.get(request_id)

    def advance_stage(self, request_id: int, target: str) -> Project | None:
        if target not in ADVANCE_TARGETS:
            raise ValueError(f"invalid stage target: {target!r}")
        project = self._by_request.get(request_id)
        if project is None or STAGE_ORDER.index(project.stage) >= STAGE_ORDER.index(target):
            return project
        project = Project(project.id, project.request_id, project.status, target)
        self._by_request[request_id] = project
        return project
