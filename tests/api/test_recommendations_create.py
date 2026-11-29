"""M4-01b: E-10 POST runs the v1.2 domain through the injected providers (memory and supabase)."""

import dataclasses
import json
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
from app.infra.memory.candidate_reader import InMemoryCandidateReader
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
EXPECTED_CODES = {c["id"]: c["expected"].get("reason_codes") for c in SEED["candidates"]}
OWNER = str(uuid.UUID(int=SEARCHER))  # the demo world's default owner of business 1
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
    schema = SPEC["paths"]["/v1/recommendations"]["post"]["responses"]["200"]["content"]["application/json"]["schema"]
    Draft202012Validator({**schema, "components": SPEC["components"]}).validate(body)


def no_score(node):
    if isinstance(node, dict):
        return all("score" not in k and no_score(v) for k, v in node.items())
    if isinstance(node, list):
        return all(no_score(v) for v in node)
    return True


def test_owner_gets_seed_demo_top3_and_snapshot_is_saved(client, snaps):
    res = client.post(URL, headers=HDR)
    assert res.status_code == 200, res.text
    body = res.json()
    schema_validate(body)
    data = body["data"]
    assert data["empty_reason"] is None and data["missing_fields"] == []
    assert [i["business_id"] for i in data["items"]] == TOP3
    assert [i["rank"] for i in data["items"]] == [1, 2, 3]
    for item in data["items"]:
        assert item["reason_codes"] == EXPECTED_CODES[item["business_id"]]
    assert no_score(body)
    saved = snaps.latest(SEARCHER)
    assert [e.business_id for e in saved.entries] == TOP3
    assert [e.rank for e in saved.entries] == [1, 2, 3]
    assert saved.list_id == data["snapshot_id"]
    assert [i["match_id"] for i in data["items"]] == [e.match_id for e in saved.entries]


def test_empty_result_returns_empty_reason_and_saves_nothing(client, snaps):
    world = DemoWorld()

    class Incomplete(InMemoryCandidateReader):
        def load_profile(self, business_id):
            return dataclasses.replace(super().load_profile(business_id), hot_times=frozenset())

    app.dependency_overrides[deps.get_candidate_reader] = lambda: Incomplete(world)
    res = client.post(URL, headers=HDR)
    assert res.status_code == 200, res.text
    schema_validate(res.json())
    data = res.json()["data"]
    assert data["items"] == []
    assert data["empty_reason"] == "profile_incomplete"
    assert data["missing_fields"] == ["hot_times"]
    assert snaps.latest(SEARCHER) is None


def test_no_token_is_401(client):
    assert client.post(URL).status_code == 401


def test_other_owners_shop_is_403_auth_forbidden(client, snaps):
    app.dependency_overrides[deps.get_authenticator] = lambda: Auth(str(uuid.UUID(int=99)))
    res = client.post(URL, headers=HDR)
    assert res.status_code == 403 and res.json()["error"]["code"] == "AUTH_FORBIDDEN"
    assert snaps.latest(SEARCHER) is None


def test_unverified_shop_is_403_business_not_verified(client, snaps):
    class Pending:
        def get_business_access(self, business_id):
            return BusinessAccess(OWNER, "pending")

    app.dependency_overrides[deps.get_business_access_reader] = lambda: Pending()
    res = client.post(URL, headers=HDR)
    assert res.status_code == 403 and res.json()["error"]["code"] == "BUSINESS_NOT_VERIFIED"
    assert snaps.latest(SEARCHER) is None


def test_supabase_mode_posts_one_batch_of_three_rows(monkeypatch):
    world = DemoWorld()
    posts, tables = [], []

    def row(i):
        p = world.profiles[i]
        return {
            "id": i, "owner_id": str(uuid.UUID(int=i)), "verification_status": "verified",
            "business_name": world.names[i], "category": p.category,
            "target_customers": sorted(p.target_customers), "mood_tags": sorted(p.mood_tags),
            "hot_times": sorted(p.hot_times), "district": p.district,
        }

    def handler(req):
        table = req.url.path.rsplit("/", 1)[-1]
        q = req.url.params
        tables.append((req.method, table))
        if table == "business_profiles":
            f = q["id"]
            if f.startswith("eq."):
                ids = [int(f[3:])]
            elif f.startswith("neq."):
                ids = [i for i in world.ids if i != int(f[4:])]
            else:
                ids = [int(x) for x in f[4:-1].split(",")]
            return httpx.Response(200, json=[row(i) for i in ids])
        if table == "collab_matches" and req.method == "POST":
            sent = json.loads(req.content)
            posts.append(sent)
            stored = [
                {**r, "id": 100 + n, "created_at": "2026-10-08T09:00:00+00:00"} for n, r in enumerate(sent)
            ]
            return httpx.Response(201, json=stored)
        if table == "collab_requests":  # fixture history: shop 3 accepted from shop 1, project in progress
            return httpx.Response(
                200, json=[{"id": 7, "sender_business_id": 1, "receiver_business_id": 3, "status": "accepted"}]
            )
        if table == "collab_projects":
            return httpx.Response(200, json=[{"request_id": 7, "status": "in_progress"}])
        return httpx.Response(200, json=[])

    client = SupabaseRestClient(
        "https://x.test/rest/v1", SecretStr("dummy"), transport=httpx.MockTransport(handler)
    )
    monkeypatch.setattr(settings, "REPO_BACKEND", "supabase")
    monkeypatch.setattr(deps, "get_supabase_client", lambda: client)
    app.dependency_overrides[deps.get_authenticator] = lambda: Auth(OWNER)
    try:
        res = TestClient(app, raise_server_exceptions=False).post(URL, headers=HDR)
    finally:
        app.dependency_overrides.clear()
    assert res.status_code == 200, res.text
    schema_validate(res.json())
    assert len(posts) == 1 and len(posts[0]) == 3
    assert [r["model_version"] for r in posts[0]] == ["v1.2"] * 3
    assert [r["match_reason"]["rank"] for r in posts[0]] == [1, 2, 3]
    assert [r["business_b_id"] for r in posts[0]] == TOP3
    assert [i["business_id"] for i in res.json()["data"]["items"]] == TOP3
    assert [t for t in tables if t == ("POST", "collab_matches")] == [("POST", "collab_matches")]
