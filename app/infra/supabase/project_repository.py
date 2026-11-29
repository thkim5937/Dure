"""Supabase REST adapter for CollabProjectRepository on collab_projects.

advance_stage is one conditional PATCH (stage in the stages below target), so concurrent
callers cannot lower the stage (BR-REQ-32).
"""

from typing import Any

from app.domain.repositories import ADVANCE_TARGETS, STAGE_ORDER, Project
from app.infra.supabase.collab_request_repository import _int
from app.infra.supabase_rest import SupabaseRestClient

TABLE = "collab_projects"


def _project(row: dict[str, Any]) -> Project:
    return Project(row["id"], row["request_id"], row["status"], row["stage"])


class SupabaseCollabProjectRepository:
    def __init__(self, client: SupabaseRestClient) -> None:
        self._client = client

    def get_by_request(self, request_id: int) -> Project | None:
        rows = self._client.select(TABLE, {"request_id": f"eq.{_int(request_id)}", "order": "id.asc", "limit": "1"})
        return _project(rows[0]) if rows else None

    def advance_stage(self, request_id: int, target: str) -> Project | None:
        if target not in ADVANCE_TARGETS:
            raise ValueError(f"invalid stage target: {target!r}")
        below = ",".join(STAGE_ORDER[: STAGE_ORDER.index(target)])
        rows = self._client.update(
            TABLE, {"request_id": f"eq.{_int(request_id)}", "stage": f"in.({below})"}, {"stage": target}
        )
        return _project(rows[0]) if rows else self.get_by_request(request_id)
