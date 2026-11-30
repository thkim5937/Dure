"""M5-02: E-14 accept runs the conditional transition and returns the project id."""

import json
from datetime import UTC, datetime

import httpx
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api import deps
from app.core.config import settings
from app.domain.repositories import BusinessAccess
from app.infra.memory.collab_request_repository import InMemoryCollabRequestRepository
from app.infra.supabase_rest import SupabaseRestClient
from app.main import app
from tests.api import test_collab_request_routes as routes
from tests.api.test_collab_request_routes import (
    ALICE,
    BOB,
    HDR,
    NOW,
    RECEIVER,
    SENDER,
    FakeAuthenticator,
    assert_error,
    validate_response,
)

api = routes.api  # reuse the routes fixture (an assignment, so test params don't shadow an import)


class Access:
    """BusinessAccessReader fake: receiver status is adjustable."""

    def __init__(self, receiver_status="verified"):
        self.receiver_status = receiver_status

    def get_business_access(self, business_id):
        if business_id == RECEIVER:
            return BusinessAccess(BOB, self.receiver_status)
        return BusinessAccess(ALICE, "verified")


def use_repo(api, repo, access=None):
    app.dependency_overrides[deps.get_collab_repository] = lambda: repo
    app.dependency_overrides[deps.get_business_access_reader] = lambda: access or Access()
    return api


def accept(api, rid, user=BOB):
    return api.as_owner(user).call("accept", rid)


def test_happy_path_matches_contract(api):
    use_repo(api, InMemoryCollabRequestRepository())
    rid = api.create()
    res = accept(api, rid)
    assert res.status_code == 200
    validate_response("accept", res)
    data = res.json()["data"]
    assert isinstance(data["project_id"], int) and not isinstance(data["project_id"], bool)
    assert data["status"] == "accepted"
    assert datetime.fromisoformat(data["responded_at"]) == NOW


def test_unknown_id_is_404(api):
    use_repo(api, InMemoryCollabRequestRepository())
    assert_error(accept(api, 999), 404, "NOT_FOUND")


def test_sender_only_owner_is_403(api):
    use_repo(api, InMemoryCollabRequestRepository())
    rid = api.create()
    assert_error(accept(api, rid, ALICE), 403, "AUTH_FORBIDDEN")


def test_unrelated_user_is_403(api):
    use_repo(api, InMemoryCollabRequestRepository())
    rid = api.create()
    assert_error(accept(api, rid, "owner-nobody"), 403, "AUTH_FORBIDDEN")


def test_unverified_receiver_is_403(api):
    access = Access()
    use_repo(api, InMemoryCollabRequestRepository(), access)
    rid = api.create()
    access.receiver_status = "pending"
    assert_error(accept(api, rid), 403, "BUSINESS_NOT_VERIFIED")


def test_unverified_receiver_beats_invalid_state(api):
    access = Access()
    use_repo(api, InMemoryCollabRequestRepository(), access)
    rid = api.create()
    assert accept(api, rid).status_code == 200
    access.receiver_status = "pending"
    assert_error(accept(api, rid), 403, "BUSINESS_NOT_VERIFIED")


def test_accept_twice_succeeds_once(api):
    use_repo(api, InMemoryCollabRequestRepository())
    rid = api.create()
    assert accept(api, rid).status_code == 200
    assert_error(accept(api, rid), 409, "REQUEST_INVALID_STATE")


def test_accept_after_cancel_is_409(api):
    use_repo(api, InMemoryCollabRequestRepository())
    rid = api.create()
    assert api.as_owner(ALICE).call("cancel", rid).status_code == 200
    assert_error(accept(api, rid), 409, "REQUEST_INVALID_STATE")


class RacyRepo(InMemoryCollabRequestRepository):
    """get() shows pending but transition() loses the race; vanishes -> the re-read finds nothing."""

    def __init__(self, vanishes):
        super().__init__()
        self.vanishes = vanishes
        self.armed = False

    def get(self, request_id):
        if self.armed and self.vanishes and getattr(self, "seen", False):
            return None
        self.seen = self.armed
        return super().get(request_id)

    def transition(self, *args, **kwargs):
        return None


def test_lost_race_is_409(api):
    repo = RacyRepo(vanishes=False)
    use_repo(api, repo)
    rid = api.create()
    repo.armed = True
    assert_error(accept(api, rid), 409, "REQUEST_INVALID_STATE")


def test_lost_race_with_row_gone_on_reread_is_404(api):
    repo = RacyRepo(vanishes=True)
    use_repo(api, repo)
    rid = api.create()
    repo.armed = True
    assert_error(accept(api, rid), 404, "NOT_FOUND")


class SpyRepo(InMemoryCollabRequestRepository):
    def __init__(self):
        super().__init__()
        self.updates = 0

    def update(self, request):
        self.updates += 1
        super().update(request)


def test_accept_never_calls_update(api):
    repo = SpyRepo()
    use_repo(api, repo)
    rid = api.create()
    assert accept(api, rid).status_code == 200
    assert repo.updates == 0


class NoProjectRepo(InMemoryCollabRequestRepository):
    def find_project_id(self, request_id):
        return None


def test_missing_project_is_500_without_detail(api):
    use_repo(api, NoProjectRepo())
    rid = api.create()
    res = accept(api, rid)
    assert_error(res, 500, "INTERNAL_ERROR")
    assert res.json()["error"]["message"] == "Internal server error."
    assert "project" not in res.text.lower()


# --- supabase mode (fake REST transport) --------------------------------------------------------


class Owns:
    def owns(self, owner_id, business_id):
        return owner_id == BOB and business_id == RECEIVER


def _row(status, responded_at=None):
    return {
        "id": 5,
        "sender_business_id": SENDER,
        "receiver_business_id": RECEIVER,
        "source": "profile",
        "status": status,
        "collaboration_types": ["other"],
        "responded_at": responded_at,
    }


def _supabase_accept(monkeypatch, handler):
    client = SupabaseRestClient(
        "https://x.test/rest/v1", SecretStr("dummy"), transport=httpx.MockTransport(handler)
    )
    monkeypatch.setattr(settings, "REPO_BACKEND", "supabase")
    monkeypatch.setattr(deps, "get_supabase_client", lambda: client)
    o = app.dependency_overrides
    o[deps.get_authenticator] = lambda: FakeAuthenticator(BOB)
    o[deps.get_business_ownership] = lambda: Owns()
    o[deps.get_business_access_reader] = lambda: Access()
    o[deps.get_clock] = lambda: lambda: NOW
    try:
        return TestClient(app, raise_server_exceptions=False).post(
            "/v1/collab-requests/5/accept", headers=HDR
        )
    finally:
        o.clear()


def test_supabase_accept_patches_conditionally_and_reads_project(monkeypatch):
    patches = []

    def handler(req):
        table = req.url.path.rsplit("/", 1)[-1]
        if req.method == "GET" and table == "collab_requests":
            return httpx.Response(200, json=[_row("pending")])
        if req.method == "PATCH":
            patches.append(req)
            return httpx.Response(200, json=[_row("accepted", NOW.isoformat())])
        if req.method == "GET" and table == "collab_projects":
            return httpx.Response(200, json=[{"id": 77}])
        raise AssertionError((req.method, req.url))

    res = _supabase_accept(monkeypatch, handler)
    assert res.status_code == 200, res.text
    assert res.json()["data"]["project_id"] == 77
    assert len(patches) == 1
    q = patches[0].url.params
    assert q["id"] == "eq.5" and q["status"] == "eq.pending"
    sent = json.loads(patches[0].content)
    assert sent["status"] == "accepted"
    assert datetime.fromisoformat(sent["responded_at"]) == NOW.astimezone(UTC)


def test_supabase_empty_patch_then_accepted_row_is_409(monkeypatch):
    reads = []

    def handler(req):
        table = req.url.path.rsplit("/", 1)[-1]
        if req.method == "GET" and table == "collab_requests":
            reads.append(1)
            return httpx.Response(
                200, json=[_row("pending" if len(reads) == 1 else "accepted", NOW.isoformat())]
            )
        if req.method == "PATCH":
            return httpx.Response(200, json=[])
        raise AssertionError((req.method, req.url))

    res = _supabase_accept(monkeypatch, handler)
    assert_error(res, 409, "REQUEST_INVALID_STATE")


def test_accept_creates_exactly_one_project(api):
    from app.infra.memory.project_repository import InMemoryCollabProjectRepository

    projects = InMemoryCollabProjectRepository()
    use_repo(api, InMemoryCollabRequestRepository(projects))
    rid = api.create()
    first = accept(api, rid)
    assert first.status_code == 200, first.text
    assert isinstance(first.json()["data"]["project_id"], int)
    assert_error(accept(api, rid), 409, "REQUEST_INVALID_STATE")
    assert [p.request_id for p in projects._by_request.values()] == [rid]
    assert projects.get_by_request(rid).id == first.json()["data"]["project_id"]
