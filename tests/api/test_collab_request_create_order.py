"""M5-01: E-13 enforces the BR-REQ-24 / D-73 check order and the D-92 conflict rules."""

import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api import deps
from app.core.config import settings
from app.domain.auth import AuthenticatedOwner, AuthenticationFailed
from app.domain.recommendation_v12 import PairHistory
from app.domain.repositories import BusinessAccess, Snapshot, SnapshotEntry
from app.infra.memory.business_ownership import InMemoryBusinessOwnership
from app.infra.memory.collab_request_repository import InMemoryCollabRequestRepository
from app.infra.memory.demo_world import DemoWorld
from app.infra.memory.recommendation_snapshot_repository import (
    InMemoryRecommendationSnapshotRepository,
)
from app.infra.supabase_rest import SupabaseRestClient
from app.main import app

NOW = datetime(2026, 10, 8, 9, 0, tzinfo=UTC)
HDR = {"Authorization": "Bearer tok"}
URL = "/v1/collab-requests"
CONSENT = {"consents": {"ai_external_transfer": True}}


def owner(i):
    return str(uuid.UUID(int=i))  # DemoWorld's default owner of business i


class Auth:
    def __init__(self, user):
        self.user = user

    def authenticate(self, credentials):
        if credentials != "tok":
            raise AuthenticationFailed("bad")
        return AuthenticatedOwner(owner_id=self.user, business_id=None, app_metadata=CONSENT)


class Snapshots:
    """Latest snapshot of any searcher: the given (match_id, business_id) entries."""

    def __init__(self, *pairs):
        self.entries = tuple(
            SnapshotEntry(m, b, i + 1, Decimal("0.5000"), (), False) for i, (m, b) in enumerate(pairs)
        )

    def latest(self, searcher_id):
        return Snapshot("list-1", NOW, self.entries) if self.entries else None


class Reader:
    """Business access fake: {id: (owner, status)}; unknown ids do not exist."""

    def __init__(self, table):
        self.table = table

    def get_business_access(self, business_id):
        row = self.table.get(business_id)
        return BusinessAccess(*row) if row else None


class Candidates:
    def __init__(self, history):
        self.history = history

    def load_candidates(self, searcher_id):
        return [], self.history


@pytest.fixture
def env():
    world = DemoWorld()
    repo = InMemoryCollabRequestRepository()
    snaps = InMemoryRecommendationSnapshotRepository()
    o = app.dependency_overrides
    o[deps.get_authenticator] = lambda: Auth(owner(1))
    o[deps.get_demo_world] = lambda: world
    o[deps.get_business_ownership] = lambda: world
    o[deps.get_collab_repository] = lambda: repo
    o[deps.get_snapshot_repository] = lambda: snaps
    o[deps.get_clock] = lambda: lambda: NOW
    yield o
    o.clear()


def post(body, user=1):
    app.dependency_overrides[deps.get_authenticator] = lambda: Auth(owner(user))
    return TestClient(app, raise_server_exceptions=False).post(URL, json=body, headers=HDR)


def body(sender=1, receiver=2, source="profile", **extra):
    return {
        "sender_business_id": sender,
        "receiver_business_id": receiver,
        "source": source,
        "collaboration_types": ["other"],
        **extra,
    }


def assert_error(res, status, code):
    assert res.status_code == status, res.text
    assert res.json()["error"]["code"] == code


def table(over):
    base = {i: (owner(i), "verified") for i in range(1, 11)}
    return Reader({**base, **over})


# --- steps 2..8, one case each ---------------------------------------------------------------


def test_step2_self_request_422(env):
    assert_error(post(body(1, 1)), 422, "REQUEST_VALIDATION_FAILED")


def test_step3_not_sender_owner_403(env):
    assert_error(post(body(2, 4), user=1), 403, "AUTH_FORBIDDEN")


def test_step4_unverified_sender_403(env):
    env[deps.get_business_access_reader] = lambda: table({1: (owner(1), "pending")})
    assert_error(post(body(1, 2)), 403, "BUSINESS_NOT_VERIFIED")


def test_step5_unknown_receiver_404(env):
    assert_error(post(body(1, 99)), 404, "NOT_FOUND")


def test_step5_unverified_receiver_404(env):
    env[deps.get_business_access_reader] = lambda: table({2: (owner(2), "pending")})
    assert_error(post(body(1, 2)), 404, "NOT_FOUND")


def test_step6_caller_owns_both_422(env):
    env[deps.get_business_ownership] = lambda: InMemoryBusinessOwnership({owner(1): {1, 2}})
    assert_error(post(body(1, 2)), 422, "REQUEST_VALIDATION_FAILED")


def test_step7_ai_recommendation_without_match_id_422(env):
    assert_error(post(body(source="ai_recommendation")), 422, "REQUEST_VALIDATION_FAILED")


def test_step7_match_id_with_no_snapshot_422(env):
    assert_error(post(body(source="ai_recommendation", match_id=1)), 422, "REQUEST_VALIDATION_FAILED")


def test_step7_match_id_not_in_latest_snapshot_422(env):
    env[deps.get_snapshot_repository] = lambda: Snapshots((7, 2))
    res = post(body(source="ai_recommendation", match_id=8))
    assert_error(res, 422, "REQUEST_VALIDATION_FAILED")


def test_step7_match_id_of_another_business_422(env):
    env[deps.get_snapshot_repository] = lambda: Snapshots((7, 4))
    res = post(body(source="ai_recommendation", match_id=7))  # receiver is 2
    assert_error(res, 422, "REQUEST_VALIDATION_FAILED")


def test_step7_ai_recommendation_with_post_id_422(env):
    env[deps.get_snapshot_repository] = lambda: Snapshots((7, 2))
    res = post(body(source="ai_recommendation", match_id=7, post_id=5))
    assert_error(res, 422, "REQUEST_VALIDATION_FAILED")


def test_step7_collab_post_without_post_id_422(env):
    assert_error(post(body(source="collab_post")), 422, "REQUEST_VALIDATION_FAILED")


def test_step7_collab_post_with_match_id_422(env):
    res = post(body(source="collab_post", post_id=5, match_id=7))
    assert_error(res, 422, "REQUEST_VALIDATION_FAILED")


@pytest.mark.parametrize("extra", [{"match_id": 7}, {"post_id": 5}])
def test_step7_profile_with_match_or_post_id_422(env, extra):
    assert_error(post(body(**extra)), 422, "REQUEST_VALIDATION_FAILED")


def test_step8_pending_in_reverse_direction_409(env):
    assert post(body(2, 4), user=2).status_code == 201
    assert_error(post(body(4, 2), user=4), 409, "REQUEST_INVALID_STATE")


def test_step8_in_progress_pair_409(env):
    assert_error(post(body(1, 3)), 409, "REQUEST_INVALID_STATE")  # DemoWorld: 1<->3 in_progress


def test_step8_completed_project_does_not_block(env):
    env[deps.get_candidate_reader] = lambda: Candidates({3: PairHistory(("accepted",), "completed")})
    assert post(body(1, 3)).status_code == 201


# --- 201 per source ----------------------------------------------------------------------------


def test_201_profile(env):
    res = post(body())
    assert res.status_code == 201
    assert res.json()["data"] == {"request_id": 1, "status": "pending"}


def test_201_collab_post(env):
    assert post(body(source="collab_post", post_id=5)).status_code == 201


def test_201_ai_recommendation_with_fake_snapshot(env):
    env[deps.get_snapshot_repository] = lambda: Snapshots((7, 2))
    assert post(body(source="ai_recommendation", match_id=7)).status_code == 201


def test_201_ai_recommendation_with_match_id_from_real_e10(env):
    client = TestClient(app, raise_server_exceptions=False)
    rec = client.post("/v1/recommendations?business_id=1", headers=HDR)
    assert rec.status_code == 200, rec.text
    item = next(i for i in rec.json()["data"]["items"] if i["business_id"] != 3)  # 1<->3 is in_progress
    res = post(
        body(1, item["business_id"], source="ai_recommendation", match_id=item["match_id"])
    )
    assert res.status_code == 201, res.text


# --- precedence --------------------------------------------------------------------------------


def test_source_error_beats_existing_pending_422(env):
    assert post(body(1, 2)).status_code == 201
    res = post(body(1, 2, source="ai_recommendation"))  # missing match_id AND a pending pair
    assert_error(res, 422, "REQUEST_VALIDATION_FAILED")


def test_unverified_sender_beats_unknown_receiver(env):
    env[deps.get_business_access_reader] = lambda: table({1: (owner(1), "pending")})
    assert_error(post(body(1, 99)), 403, "BUSINESS_NOT_VERIFIED")


# --- supabase mode -----------------------------------------------------------------------------


def test_supabase_mode_create_reaches_201_and_insert_has_no_id(monkeypatch):
    world = DemoWorld()
    list_id = str(uuid.uuid4())
    inserts = []

    def profile(i):
        p = world.profiles[i]
        return {
            "id": i, "owner_id": owner(i), "verification_status": "verified",
            "business_name": world.names[i], "category": p.category,
            "target_customers": sorted(p.target_customers), "mood_tags": sorted(p.mood_tags),
            "hot_times": sorted(p.hot_times), "district": p.district,
        }

    match = {
        "id": 31, "business_b_id": 2, "match_score": 0.5, "created_at": "2026-10-08T09:00:00+00:00",
        "match_reason": {
            "list_id": list_id, "rank": 1, "score": "0.5000",
            "reason_codes": ["slow_time_overlap"], "past_collaboration": False,
        },
    }

    def handler(req):
        table_name = req.url.path.rsplit("/", 1)[-1]
        q = req.url.params
        if req.method == "POST":
            assert table_name == "collab_requests"
            data = json.loads(req.content)
            inserts.append(data)
            return httpx.Response(201, json=[{**data, "id": 9}])
        assert req.method == "GET"
        if table_name == "business_profiles":
            f = q["id"]
            if f.startswith("eq."):
                ids = [int(f[3:])]
            elif f.startswith("neq."):
                ids = [i for i in world.ids if i != int(f[4:])]
            else:
                ids = [int(x) for x in f[4:-1].split(",")]
            return httpx.Response(200, json=[profile(i) for i in ids])
        if table_name == "collab_matches":
            rows = [{"match_reason": match["match_reason"]}] if q.get("limit") == "1" else [match]
            return httpx.Response(200, json=rows)
        return httpx.Response(200, json=[])  # no requests, projects, posts or photos

    client = SupabaseRestClient(
        "https://x.test/rest/v1", SecretStr("dummy"), transport=httpx.MockTransport(handler)
    )
    monkeypatch.setattr(settings, "REPO_BACKEND", "supabase")
    monkeypatch.setattr(deps, "get_supabase_client", lambda: client)
    app.dependency_overrides[deps.get_authenticator] = lambda: Auth(owner(1))
    try:
        res = TestClient(app, raise_server_exceptions=False).post(
            URL, json=body(source="ai_recommendation", match_id=31), headers=HDR
        )
    finally:
        app.dependency_overrides.clear()
        assert res.status_code == 201, res.text
    assert res.json()["data"] == {"request_id": 9, "status": "pending"}
    assert len(inserts) == 1 and "id" not in inserts[0]
    assert inserts[0]["match_id"] == 31


def test_supabase_pending_pair_unique_violation_is_409(monkeypatch):
    """A racing duplicate pending request: the DB unique index (23505) on the POST becomes 409."""
    world = DemoWorld()
    posts = []

    def handler(req):
        table_name = req.url.path.rsplit("/", 1)[-1]
        if req.method == "POST":
            assert table_name == "collab_requests"
            posts.append(req)
            return httpx.Response(
                409,
                json={
                    "code": "23505",
                    "message": 'duplicate key value violates unique constraint "uq_pending_pair"',
                    "details": "Key already exists.",
                },
            )
        assert req.method == "GET"
        if table_name == "business_profiles":
            f = req.url.params["id"]
            ids = [int(f[3:])] if f.startswith("eq.") else [i for i in world.ids if i != int(f[4:])]
            return httpx.Response(
                200,
                json=[
                    {
                        "id": i, "owner_id": owner(i), "verification_status": "verified",
                        "category": world.profiles[i].category, "target_customers": [], "mood_tags": [],
                        "hot_times": [], "district": world.districts[i],
                    }
                    for i in ids
                ],
            )
        return httpx.Response(200, json=[])  # no pending request visible: the race is lost at INSERT time

    client = SupabaseRestClient(
        "https://x.test/rest/v1", SecretStr("dummy"), transport=httpx.MockTransport(handler)
    )
    monkeypatch.setattr(settings, "REPO_BACKEND", "supabase")
    monkeypatch.setattr(deps, "get_supabase_client", lambda: client)
    app.dependency_overrides[deps.get_authenticator] = lambda: Auth(owner(1))
    try:
        res = TestClient(app, raise_server_exceptions=False).post(URL, json=body(), headers=HDR)
    finally:
        app.dependency_overrides.clear()
    assert_error(res, 409, "REQUEST_INVALID_STATE")
    assert len(posts) == 1
