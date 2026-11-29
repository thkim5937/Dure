"""M4-02: E-11 GET returns the newest saved snapshot, rebuilt to the same shape as E-10 POST."""

import uuid
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from pydantic import SecretStr

from app.api import deps
from app.core.config import settings
from app.domain.auth import AuthenticatedOwner, AuthenticationFailed
from app.domain.repositories import BusinessAccess
from app.infra.memory.demo_world import DemoWorld
from app.infra.memory.recommendation_snapshot_repository import (
    InMemoryRecommendationSnapshotRepository,
)
from app.infra.supabase_rest import SupabaseRestClient
from app.main import app
from tools.mock_server import SPEC

SHEET = Path(__file__).parents[1] / "domain/fixtures/recommendation_v1_2_answer_sheet.yaml"
SEED = yaml.safe_load(SHEET.read_text(encoding="utf-8"))["worlds"]["SEED_demo"]
SEARCHER = SEED["searcher"]["id"]
TOP3 = SEED["expected_top3"]
OWNER = str(uuid.UUID(int=SEARCHER))
HDR = {"Authorization": "Bearer tok"}
URL = f"/v1/recommendations?business_id={SEARCHER}"
NOW = datetime(2026, 10, 8, 9, 0, tzinfo=UTC)


class Auth:
    def __init__(self, user):
        self.user = user

    def authenticate(self, credentials):
        if credentials != "tok":
            raise AuthenticationFailed("bad")
        return AuthenticatedOwner(owner_id=self.user, business_id=None, app_metadata={})


@pytest.fixture
def snaps():
    return InMemoryRecommendationSnapshotRepository()


@pytest.fixture
def client(snaps):
    deps.get_demo_world.cache_clear()
    app.dependency_overrides[deps.get_authenticator] = lambda: Auth(OWNER)
    app.dependency_overrides[deps.get_demo_world] = lambda: DemoWorld()
    app.dependency_overrides[deps.get_snapshot_repository] = lambda: snaps
    app.dependency_overrides[deps.get_clock] = lambda: lambda: NOW
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()
    deps.get_demo_world.cache_clear()


def schema_validate(body):
    schema = SPEC["paths"]["/v1/recommendations"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    Draft202012Validator({**schema, "components": SPEC["components"]}).validate(body)


def test_no_snapshot_yet_is_200_no_list_yet(client):
    res = client.get(URL, headers=HDR)
    assert res.status_code == 200, res.text
    body = res.json()
    schema_validate(body)
    data = body["data"]
    assert data["empty_reason"] == "no_list_yet"
    assert data["items"] == [] and data["missing_fields"] == []
    assert data["snapshot_id"] == ""


def test_get_after_post_equals_post_and_matches_answer_sheet(client):
    posted = client.post(URL, headers=HDR).json()["data"]
    res = client.get(URL, headers=HDR)
    assert res.status_code == 200, res.text
    schema_validate(res.json())
    got = res.json()["data"]
    assert got["snapshot_id"] == posted["snapshot_id"] != ""
    assert got["created_at"] == posted["created_at"]
    assert got["items"] == posted["items"]
    assert [i["business_id"] for i in got["items"]] == TOP3
    assert [i["rank"] for i in got["items"]] == [1, 2, 3]


def test_two_posts_in_a_row_get_returns_the_second(client):
    first = client.post(URL, headers=HDR).json()["data"]["snapshot_id"]
    second = client.post(URL, headers=HDR).json()["data"]["snapshot_id"]
    assert first != second
    assert client.get(URL, headers=HDR).json()["data"]["snapshot_id"] == second


def test_no_token_is_401(client):
    assert client.get(URL).status_code == 401


def test_other_owners_shop_is_403_auth_forbidden(client):
    app.dependency_overrides[deps.get_authenticator] = lambda: Auth(str(uuid.UUID(int=99)))
    res = client.get(URL, headers=HDR)
    assert res.status_code == 403 and res.json()["error"]["code"] == "AUTH_FORBIDDEN"


def test_unverified_shop_is_403_business_not_verified(client):
    class Pending:
        def get_business_access(self, business_id):
            return BusinessAccess(OWNER, "pending")

    app.dependency_overrides[deps.get_business_access_reader] = lambda: Pending()
    res = client.get(URL, headers=HDR)
    assert res.status_code == 403 and res.json()["error"]["code"] == "BUSINESS_NOT_VERIFIED"


def test_supabase_mode_reads_newest_batch_in_rank_order(monkeypatch):
    world = DemoWorld()
    new_list = str(uuid.uuid4())

    def match(row_id, rank, business_id):
        return {
            "id": row_id, "business_b_id": business_id, "match_score": 0.5,
            "created_at": "2026-10-08T09:00:00+00:00",
            "match_reason": {
                "list_id": new_list, "rank": rank, "score": "0.5000",
                "reason_codes": ["slow_time_overlap"], "past_collaboration": False,
            },
        }

    # stored out of rank order on purpose: 3, 1, 2
    new_rows = [match(20 + r, r, TOP3[r - 1]) for r in (3, 1, 2)]
    matches_calls = []

    def row(i):
        p = world.profiles[i]
        return {
            "id": i, "owner_id": str(uuid.UUID(int=i)), "verification_status": "verified",
            "business_name": world.names[i], "category": p.category,
            "target_customers": sorted(p.target_customers), "mood_tags": sorted(p.mood_tags),
            "hot_times": sorted(p.hot_times), "district": p.district,
        }

    def handler(req):
        assert req.method == "GET"
        table = req.url.path.rsplit("/", 1)[-1]
        q = req.url.params
        if table == "business_profiles":
            f = q["id"]
            if f.startswith("eq."):
                ids = [int(f[3:])]
            elif f.startswith("neq."):
                ids = [i for i in world.ids if i != int(f[4:])]
            else:
                ids = [int(x) for x in f[4:-1].split(",")]
            return httpx.Response(200, json=[row(i) for i in ids])
        if table == "collab_matches":
            matches_calls.append(dict(q))
            if q.get("limit") == "1":  # head query: newest row decides the list
                return httpx.Response(200, json=[{"match_reason": new_rows[0]["match_reason"]}])
            assert q["match_reason->>list_id"] == f"eq.{new_list}"
            return httpx.Response(200, json=new_rows)
        return httpx.Response(200, json=[])

    client = SupabaseRestClient(
        "https://x.test/rest/v1", SecretStr("dummy"), transport=httpx.MockTransport(handler)
    )
    monkeypatch.setattr(settings, "REPO_BACKEND", "supabase")
    monkeypatch.setattr(deps, "get_supabase_client", lambda: client)
    app.dependency_overrides[deps.get_authenticator] = lambda: Auth(OWNER)
    try:
        res = TestClient(app, raise_server_exceptions=False).get(URL, headers=HDR)
    finally:
        app.dependency_overrides.clear()
    assert res.status_code == 200, res.text
    schema_validate(res.json())
    data = res.json()["data"]
    assert data["snapshot_id"] == new_list
    assert [i["rank"] for i in data["items"]] == [1, 2, 3]
    assert [i["business_id"] for i in data["items"]] == TOP3
    assert [i["business_name"] for i in data["items"]] == [world.names[b] for b in TOP3]
    assert [i["match_id"] for i in data["items"]] == [21, 22, 23]
    assert len(matches_calls) == 2
