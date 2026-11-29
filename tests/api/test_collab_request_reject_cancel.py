"""M5-03: E-15 reject and E-16 cancel use the conditional transition with the D-73 guard order."""

import json
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api import deps
from app.core.config import settings
from app.domain.repositories import BusinessAccess
from app.infra.memory.collab_request_repository import InMemoryCollabRequestRepository
from app.infra.supabase_rest import SupabaseRestClient
from app.main import app
from tests.api import test_collab_request_routes as routes
from tests.api.test_collab_request_accept import RacyRepo, SpyRepo, _row, use_repo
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

api = routes.api

# op -> (acting owner, wrong-side owner, target status, acting business id)
OPS = {
    "reject": (BOB, ALICE, "rejected", RECEIVER),
    "cancel": (ALICE, BOB, "cancelled", SENDER),
}
both = pytest.mark.parametrize("op", OPS)


class Access:
    """BusinessAccessReader fake: per-business verification status."""

    def __init__(self):
        self.status = {SENDER: "verified", RECEIVER: "verified"}

    def get_business_access(self, business_id):
        return BusinessAccess(ALICE if business_id == SENDER else BOB, self.status[business_id])


def act(api, op, rid, user=None):
    return api.as_owner(user or OPS[op][0]).call(op, rid)


@both
def test_happy_path_matches_contract(api, op):
    use_repo(api, InMemoryCollabRequestRepository())
    rid = api.create()
    res = act(api, op, rid)
    assert res.status_code == 200
    validate_response(op, res)
    data = res.json()["data"]
    assert data["status"] == OPS[op][2]
    assert datetime.fromisoformat(data["responded_at"]) == NOW
    assert "reason" not in data


@both
def test_unknown_id_is_404(api, op):
    use_repo(api, InMemoryCollabRequestRepository())
    assert_error(act(api, op, 999), 404, "NOT_FOUND")


@both
@pytest.mark.parametrize("who", ["wrong_side", "unrelated"])
def test_wrong_caller_is_403(api, op, who):
    use_repo(api, InMemoryCollabRequestRepository())
    rid = api.create()
    user = OPS[op][1] if who == "wrong_side" else "owner-nobody"
    assert_error(act(api, op, rid, user), 403, "AUTH_FORBIDDEN")


@both
def test_unverified_acting_business_is_403(api, op):
    access = Access()
    use_repo(api, InMemoryCollabRequestRepository(), access)
    rid = api.create()
    access.status[OPS[op][3]] = "pending"
    assert_error(act(api, op, rid), 403, "BUSINESS_NOT_VERIFIED")


@both
def test_unverified_acting_business_beats_invalid_state(api, op):
    access = Access()
    use_repo(api, InMemoryCollabRequestRepository(), access)
    rid = api.create()
    assert api.as_owner(BOB).call("accept", rid).status_code == 200
    access.status[OPS[op][3]] = "pending"
    assert_error(act(api, op, rid), 403, "BUSINESS_NOT_VERIFIED")


@both
@pytest.mark.parametrize("first", ["accept", "reject", "cancel"])
def test_non_pending_is_409(api, op, first):
    use_repo(api, InMemoryCollabRequestRepository())
    rid = api.create()
    owner = BOB if first != "cancel" else ALICE
    assert api.as_owner(owner).call(first, rid).status_code == 200
    assert_error(act(api, op, rid), 409, "REQUEST_INVALID_STATE")


@both
def test_twice_succeeds_once(api, op):
    use_repo(api, InMemoryCollabRequestRepository())
    rid = api.create()
    assert act(api, op, rid).status_code == 200
    assert_error(act(api, op, rid), 409, "REQUEST_INVALID_STATE")


@both
def test_lost_race_is_409(api, op):
    repo = RacyRepo(vanishes=False)
    use_repo(api, repo)
    rid = api.create()
    repo.armed = True
    assert_error(act(api, op, rid), 409, "REQUEST_INVALID_STATE")


@both
def test_lost_race_with_row_gone_on_reread_is_404(api, op):
    repo = RacyRepo(vanishes=True)
    use_repo(api, repo)
    rid = api.create()
    repo.armed = True
    assert_error(act(api, op, rid), 404, "NOT_FOUND")


@both
def test_never_calls_update(api, op):
    repo = SpyRepo()
    use_repo(api, repo)
    rid = api.create()
    assert act(api, op, rid).status_code == 200
    assert repo.updates == 0


@both
def test_pending_no_longer_blocks_new_request(api, op):
    use_repo(api, InMemoryCollabRequestRepository())
    rid = api.create()
    assert act(api, op, rid).status_code == 200
    assert api.as_owner(ALICE).create() != rid  # create asserts 201


# --- supabase mode (fake REST transport) --------------------------------------------------------


class Owns:
    def owns(self, owner_id, business_id):
        return (owner_id, business_id) in {(ALICE, SENDER), (BOB, RECEIVER)}


def _supabase(monkeypatch, handler, op):
    client = SupabaseRestClient(
        "https://x.test/rest/v1", SecretStr("dummy"), transport=httpx.MockTransport(handler)
    )
    monkeypatch.setattr(settings, "REPO_BACKEND", "supabase")
    monkeypatch.setattr(deps, "get_supabase_client", lambda: client)
    o = app.dependency_overrides
    o[deps.get_authenticator] = lambda: FakeAuthenticator(OPS[op][0])
    o[deps.get_business_ownership] = lambda: Owns()
    o[deps.get_business_access_reader] = lambda: Access()
    o[deps.get_clock] = lambda: lambda: NOW
    try:
        return TestClient(app, raise_server_exceptions=False).post(
            f"/v1/collab-requests/5/{op}", headers=HDR
        )
    finally:
        o.clear()


@both
def test_supabase_patches_conditionally(monkeypatch, op):
    patches = []
    target = OPS[op][2]

    def handler(req):
        if req.method == "GET":
            return httpx.Response(200, json=[_row("pending")])
        patches.append(req)
        return httpx.Response(200, json=[_row(target, NOW.isoformat())])

    res = _supabase(monkeypatch, handler, op)
    assert res.status_code == 200, res.text
    assert len(patches) == 1
    q = patches[0].url.params
    assert q["id"] == "eq.5" and q["status"] == "eq.pending"
    sent = json.loads(patches[0].content)
    assert sent["status"] == target
    assert datetime.fromisoformat(sent["responded_at"]) == NOW.astimezone(UTC)


@both
def test_supabase_empty_patch_then_non_pending_row_is_409(monkeypatch, op):
    reads = []

    def handler(req):
        if req.method == "GET":
            reads.append(1)
            return httpx.Response(
                200, json=[_row("pending" if len(reads) == 1 else "accepted", NOW.isoformat())]
            )
        return httpx.Response(200, json=[])

    assert_error(_supabase(monkeypatch, handler, op), 409, "REQUEST_INVALID_STATE")
