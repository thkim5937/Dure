"""Contract tests: every CollabRequestRepository implementation must pass these.

To cover a new implementation (e.g. database-backed), add its factory to FACTORIES.
"""

import json
import re
from datetime import UTC, datetime

import httpx
import pytest
from pydantic import SecretStr

from app.domain.collab_request import (
    CollabType,
    RequestSource,
    RequestStatus,
    accept,
    cancel,
    create_request,
    draft_request,
)
from app.domain.repositories import AlreadyExists, NotFoundInRepository
from app.infra.memory.collab_request_repository import InMemoryCollabRequestRepository
from app.infra.supabase.collab_request_repository import SupabaseCollabRequestRepository
from app.infra.supabase_rest import SupabaseRestClient


class FakePostgrest:
    """Behaves like PostgREST for collab_requests (+ the accept trigger's collab_projects)."""

    def __init__(self):
        self.rows: list[dict] = []
        self.projects: list[dict] = []
        self.calls: list[httpx.Request] = []
        self._next = 1

    def transport(self):
        return httpx.MockTransport(self.handle)

    @staticmethod
    def _match(row, params):
        for key, val in params.items():
            if key in ("select", "order", "limit"):
                continue
            if key == "or":
                pairs = re.findall(r"and\((\w+)\.eq\.(\d+),(\w+)\.eq\.(\d+)\)", val)
                if not any(row[c1] == int(v1) and row[c2] == int(v2) for c1, v1, c2, v2 in pairs):
                    return False
            else:
                want = int(val[3:]) if val[3:].isdigit() else val[3:]
                if row[key] != want:
                    return False
        return True

    def handle(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(req)
        params = dict(req.url.params)
        table = req.url.path.rsplit("/", 1)[-1]
        if table == "collab_projects":
            return httpx.Response(200, json=[p for p in self.projects if self._match(p, params)])
        if req.method == "POST":
            body = json.loads(req.content)
            if "id" in body and any(r["id"] == body["id"] for r in self.rows):
                err = {"code": "23505", "message": 'duplicate key value violates unique constraint "collab_requests_pkey"'}
                return httpx.Response(409, json=err)
            row = {"id": self._next, "created_at": "2026-01-01T00:00:00+00:00", "responded_at": None} | body
            self._next = max(self._next, row["id"]) + 1
            self.rows.append(row)
            return httpx.Response(201, json=[row])
        rows = [r for r in self.rows if self._match(r, params)]
        if req.method == "PATCH":
            for r in rows:
                r.update(json.loads(req.content))
                if r["status"] == "accepted" and not any(p["request_id"] == r["id"] for p in self.projects):
                    self.projects.append({"id": len(self.projects) + 1, "request_id": r["id"]})
        elif "limit" in params:
            rows = rows[: int(params["limit"])]
        return httpx.Response(200, json=rows)


def rest_repo(fake=None):
    fake = fake or FakePostgrest()
    client = SupabaseRestClient("https://x.test/rest/v1", SecretStr("dummy"), transport=fake.transport())
    return SupabaseCollabRequestRepository(client)


FACTORIES = [InMemoryCollabRequestRepository, rest_repo]


@pytest.fixture(params=FACTORIES, ids=lambda f: f.__name__)
def repo(request):
    return request.param()


# M1-04: reshaped to contract v0.3.0 / DB values (D-11)
def req(id, sender=1, receiver=2, source=RequestSource.PROFILE, post_id=None):
    return create_request(id, sender, receiver, source, [CollabType.OTHER], post_id=post_id)


def test_add_then_get(repo):
    r = req(1)
    repo.add(r)
    assert repo.get(1) == r


def test_get_unknown_returns_none(repo):
    assert repo.get(999) is None


def test_add_duplicate_id_raises(repo):
    repo.add(req(1))
    with pytest.raises(AlreadyExists):
        repo.add(req(1, sender=3))


def test_update_replaces_stored_request(repo):
    r = req(1)
    repo.add(r)
    accepted = accept(r, 2, datetime(2026, 1, 1, tzinfo=UTC))
    repo.update(accepted)
    assert repo.get(1) == accepted
    assert repo.get(1).status == RequestStatus.ACCEPTED


def test_update_persists_cancelled_with_responded_at(repo):
    r = req(1)
    repo.add(r)
    now = datetime(2026, 1, 1, tzinfo=UTC)
    repo.update(cancel(r, 1, now))
    stored = repo.get(1)
    assert stored.status == RequestStatus.CANCELLED
    assert stored.responded_at == now


def test_update_unknown_raises(repo):
    with pytest.raises(NotFoundInRepository):
        repo.update(req(999))


def test_list_sent_and_received_filter_in_insertion_order(repo):
    a_to_b = req(1, 1, 2)
    c_to_a = req(2, 3, 1)
    a_to_c = req(3, 1, 3)
    b_to_c = req(4, 2, 3)
    for r in (a_to_b, c_to_a, a_to_c, b_to_c):
        repo.add(r)
    assert repo.list_sent(1) == [a_to_b, a_to_c]
    assert repo.list_received(3) == [a_to_c, b_to_c]
    assert repo.list_sent(99) == []
    assert repo.list_received(99) == []


@pytest.mark.parametrize("source", list(RequestSource))
def test_all_sources_round_trip(repo, source):
    r = req(1, source=source, post_id=10 if source == RequestSource.COLLAB_POST else None)
    repo.add(r)
    assert repo.get(1) == r


def test_get_by_integer_id_returns_stored_request(repo):
    r = req(42)
    repo.add(r)
    assert repo.get(42) == r
    assert repo.get(43) is None


def test_get_pending_between_finds_both_directions(repo):
    r = req(1, 1, 2)
    repo.add(r)
    assert repo.get_pending_between(1, 2) == r
    assert repo.get_pending_between(2, 1) == r


def test_get_pending_between_ignores_non_pending(repo):
    r = req(1, 1, 2)
    repo.add(r)
    repo.update(accept(r, 2, datetime(2026, 1, 1, tzinfo=UTC)))
    assert repo.get_pending_between(1, 2) is None


def test_get_pending_between_none_when_absent_or_other_pair(repo):
    assert repo.get_pending_between(1, 2) is None
    repo.add(req(1, 1, 3))
    assert repo.get_pending_between(1, 2) is None


def test_find_project_id_for_accepted_request(repo):
    r = req(1)
    repo.add(r)
    repo.update(accept(r, 2, datetime(2026, 1, 1, tzinfo=UTC)))
    project_id = repo.find_project_id(1)
    assert isinstance(project_id, int) and project_id >= 1


def test_find_project_id_none_for_pending_or_unknown_request(repo):
    repo.add(req(1))
    assert repo.find_project_id(1) is None
    assert repo.find_project_id(999) is None


def test_each_accepted_request_gets_its_own_project(repo):
    for i, receiver in ((1, 2), (2, 3)):
        r = req(i, 1, receiver)
        repo.add(r)
        repo.update(accept(r, receiver, datetime(2026, 1, 1, tzinfo=UTC)))
    assert repo.find_project_id(1) != repo.find_project_id(2)


def new(sender=1, receiver=2):
    return draft_request(sender, receiver, RequestSource.PROFILE, [CollabType.OTHER])


def test_create_assigns_increasing_ids_and_returns_stored_entity(repo):
    first, second = repo.create(new(1, 2)), repo.create(new(1, 3))
    assert 0 < first.id < second.id
    assert first.status == RequestStatus.PENDING and first.responded_at is None
    assert repo.get(first.id) == first and repo.get(second.id) == second


def test_transition_succeeds_once(repo):
    created = repo.create(new())
    now = datetime(2026, 1, 1, tzinfo=UTC)
    moved = repo.transition(created.id, RequestStatus.PENDING, RequestStatus.ACCEPTED, now)
    assert moved.status == RequestStatus.ACCEPTED and moved.responded_at == now
    assert repo.get(created.id) == moved
    assert repo.transition(created.id, RequestStatus.PENDING, RequestStatus.ACCEPTED, now) is None
    assert repo.find_project_id(created.id) is not None


def test_transition_unknown_id_returns_none(repo):
    now = datetime(2026, 1, 1, tzinfo=UTC)
    assert repo.transition(999, RequestStatus.PENDING, RequestStatus.CANCELLED, now) is None


def test_created_request_found_between_pair_in_both_directions(repo):
    created = repo.create(new(1, 2))
    assert repo.get_pending_between(1, 2) == created
    assert repo.get_pending_between(2, 1) == created


def test_rest_transition_is_a_conditional_patch_with_return_representation():
    fake = FakePostgrest()
    repo = rest_repo(fake)
    created = repo.create(new())
    fake.calls.clear()
    now = datetime(2026, 1, 1, tzinfo=UTC)
    repo.transition(created.id, RequestStatus.PENDING, RequestStatus.REJECTED, now)
    (call,) = fake.calls
    assert call.method == "PATCH"
    assert dict(call.url.params) == {"id": f"eq.{created.id}", "status": "eq.pending"}
    assert call.headers["Prefer"] == "return=representation"
    assert json.loads(call.content) == {"status": "rejected", "responded_at": now.isoformat()}


def test_rest_insert_sends_explicit_pending_status():
    fake = FakePostgrest()
    rest_repo(fake).create(new())
    (call,) = fake.calls
    assert call.method == "POST" and call.headers["Prefer"] == "return=representation"
    body = json.loads(call.content)
    assert body["status"] == "pending" and "id" not in body
