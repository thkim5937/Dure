"""Supabase REST adapter for CollabRequestRepository (E-13..E-16).

The database assigns ids. service_role bypasses the DB status trigger, so the server enforces
state rules; `transition` is the conditional PATCH that makes a double accept succeed once.
Only ints and enum values reach the query string.
"""

from datetime import datetime
from typing import Any

from app.domain.collab_request import (
    CollabRequest,
    CollabType,
    NewCollabRequest,
    RequestSource,
    RequestStatus,
)
from app.domain.repositories import NotFoundInRepository
from app.infra.supabase_rest import SupabaseRestClient

TABLE = "collab_requests"
PROJECTS = "collab_projects"


def _int(value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError("ids must be ints")
    return value


def _entity(row: dict[str, Any]) -> CollabRequest:
    responded = row.get("responded_at")
    return CollabRequest(
        id=row["id"],
        sender_business_id=row["sender_business_id"],
        receiver_business_id=row["receiver_business_id"],
        source=RequestSource(row["source"]),
        status=RequestStatus(row["status"]),
        post_id=row.get("post_id"),
        message=row.get("message"),
        match_id=row.get("match_id"),
        collaboration_types=tuple(CollabType(t) for t in row.get("collaboration_types") or ()),
        preferred_period=row.get("preferred_period"),
        responded_at=datetime.fromisoformat(responded) if responded else None,
    )


def _body(new: NewCollabRequest) -> dict[str, Any]:
    return {
        "sender_business_id": _int(new.sender_business_id),
        "receiver_business_id": _int(new.receiver_business_id),
        "match_id": new.match_id,
        "post_id": new.post_id,
        "message": new.message,
        "source": new.source.value,
        "status": RequestStatus.PENDING.value,
        "collaboration_types": [t.value for t in new.collaboration_types],
        "preferred_period": new.preferred_period,
    }


class SupabaseCollabRequestRepository:
    def __init__(self, client: SupabaseRestClient) -> None:
        self._client = client

    def create(self, new: NewCollabRequest) -> CollabRequest:
        return _entity(self._client.insert(TABLE, _body(new))[0])

    def add(self, request: CollabRequest) -> None:
        """Insert under the request's own id (seeding/import). 23505 -> AlreadyExists."""
        row = _body(request) | {"id": _int(request.id), "status": request.status.value}
        self._client.insert(TABLE, row)

    def get(self, request_id: int) -> CollabRequest | None:
        rows = self._client.select(TABLE, {"id": f"eq.{_int(request_id)}", "limit": "1"})
        return _entity(rows[0]) if rows else None

    def update(self, request: CollabRequest) -> None:
        values = {
            "status": request.status.value,
            "responded_at": request.responded_at.isoformat() if request.responded_at else None,
        }
        if not self._client.update(TABLE, {"id": f"eq.{_int(request.id)}"}, values):
            raise NotFoundInRepository(request.id)

    def transition(
        self,
        request_id: int,
        from_status: RequestStatus,
        to_status: RequestStatus,
        responded_at: datetime,
    ) -> CollabRequest | None:
        rows = self._client.update(
            TABLE,
            {"id": f"eq.{_int(request_id)}", "status": f"eq.{RequestStatus(from_status).value}"},
            {"status": RequestStatus(to_status).value, "responded_at": responded_at.isoformat()},
        )
        return _entity(rows[0]) if rows else None

    def find_project_id(self, request_id: int) -> int | None:
        rows = self._client.select(
            PROJECTS, {"select": "id", "request_id": f"eq.{_int(request_id)}", "limit": "1"}
        )
        return rows[0]["id"] if rows else None

    def list_sent(self, business_id: int) -> list[CollabRequest]:
        return self._list("sender_business_id", business_id)

    def list_received(self, business_id: int) -> list[CollabRequest]:
        return self._list("receiver_business_id", business_id)

    def _list(self, column: str, business_id: int) -> list[CollabRequest]:
        rows = self._client.select(TABLE, {column: f"eq.{_int(business_id)}", "order": "id.asc"})
        return [_entity(r) for r in rows]

    def get_pending_between(self, business_a_id: int, business_b_id: int) -> CollabRequest | None:
        a, b = _int(business_a_id), _int(business_b_id)
        pair = (
            f"(and(sender_business_id.eq.{a},receiver_business_id.eq.{b}),"
            f"and(sender_business_id.eq.{b},receiver_business_id.eq.{a}))"
        )
        rows = self._client.select(
            TABLE, {"or": pair, "status": "eq.pending", "order": "id.asc", "limit": "1"}
        )
        return _entity(rows[0]) if rows else None
