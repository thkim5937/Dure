"""M4-03: E-12 fit summary uses the v1.2 domain through CandidateReader; reason codes only."""

import dataclasses
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from pydantic import SecretStr

from app.api import deps
from app.core.config import settings
from app.domain.recommendation_v12 import PairHistory
from app.domain.repositories import BusinessAccess
from app.infra.memory.candidate_reader import InMemoryCandidateReader
from app.infra.memory.demo_world import DemoWorld
from app.infra.supabase_rest import SupabaseRestClient
from app.main import app
from tests.api.test_recommendations_create import (
    EXPECTED_CODES,
    HDR,
    OWNER,
    SEARCHER,
    TOP3,
    Auth,
    no_score,
)
from tools.mock_server import SPEC

OP = SPEC["paths"]["/v1/businesses/{id}/match-reasons"]["get"]


def url(target, business_id=SEARCHER):
    return f"/v1/businesses/{target}/match-reasons?business_id={business_id}"


@pytest.fixture
def client():
    deps.get_demo_world.cache_clear()
    app.dependency_overrides[deps.get_authenticator] = lambda: Auth(OWNER)
    app.dependency_overrides[deps.get_demo_world] = lambda: DemoWorld()
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()
    deps.get_demo_world.cache_clear()


def schema_validate(body):
    schema = OP["responses"]["200"]["content"]["application/json"]["schema"]
    Draft202012Validator({**schema, "components": SPEC["components"]}).validate(body)


def no_score_keys(node):
    return no_score(node)  # asserts no key containing "score" at any level


def test_shop_2_matches_e10_and_answer_sheet(client):
    e10 = client.post(f"/v1/recommendations?business_id={SEARCHER}", headers=HDR).json()["data"]["items"]
    e10_codes = {i["business_id"]: i["reason_codes"] for i in e10}
    res = client.get(url(2), headers=HDR)
    assert res.status_code == 200, res.text
    schema_validate(res.json())
    assert res.json()["data"]["reason_codes"] == e10_codes[2] == EXPECTED_CODES[2]


@pytest.mark.parametrize("target", TOP3)
def test_response_has_reason_codes_only_no_score(client, target):
    body = client.get(url(target), headers=HDR).json()
    schema_validate(body)
    assert set(body) == {"data"} and set(body["data"]) == {"reason_codes"}
    assert no_score_keys(body)
    assert body["data"]["reason_codes"] == EXPECTED_CODES[target]


def test_in_progress_pair_still_returns_codes(client):
    res = client.get(url(3), headers=HDR)  # shop 3 has a project in progress with shop 1
    assert res.status_code == 200, res.text
    schema_validate(res.json())
    codes = res.json()["data"]["reason_codes"]
    assert codes and all(isinstance(c, str) for c in codes)
    assert no_score_keys(res.json())


def test_self_is_404(client):
    res = client.get(url(SEARCHER), headers=HDR)
    assert res.status_code == 404 and res.json()["error"]["code"] == "NOT_FOUND"


def test_unknown_target_is_404(client):
    assert client.get(url(999), headers=HDR).status_code == 404


def test_unverified_target_is_404(client):
    class NoShop2(InMemoryCandidateReader):
        def load_candidates(self, searcher_id):
            cands, hist = super().load_candidates(searcher_id)
            return [c for c in cands if c.id != 2], hist  # unverified shops are never candidates

    app.dependency_overrides[deps.get_candidate_reader] = lambda: NoShop2(DemoWorld())
    assert client.get(url(2), headers=HDR).status_code == 404


def test_pending_pair_is_404(client):
    class Pending(InMemoryCandidateReader):
        def load_candidates(self, searcher_id):
            cands, hist = super().load_candidates(searcher_id)
            return cands, {**hist, 2: PairHistory(request_statuses=("pending",))}

    app.dependency_overrides[deps.get_candidate_reader] = lambda: Pending(DemoWorld())
    assert client.get(url(2), headers=HDR).status_code == 404


def test_incomplete_target_profile_is_404(client):
    class Incomplete(InMemoryCandidateReader):
        def load_candidates(self, searcher_id):
            cands, hist = super().load_candidates(searcher_id)
            return [dataclasses.replace(c, hot_times=frozenset()) if c.id == 2 else c for c in cands], hist

    app.dependency_overrides[deps.get_candidate_reader] = lambda: Incomplete(DemoWorld())
    assert client.get(url(2), headers=HDR).status_code == 404


def test_no_token_is_401(client):
    assert client.get(url(2)).status_code == 401


def test_other_owners_shop_is_403_auth_forbidden(client):
    app.dependency_overrides[deps.get_authenticator] = lambda: Auth(str(uuid.UUID(int=99)))
    res = client.get(url(2), headers=HDR)
    assert res.status_code == 403 and res.json()["error"]["code"] == "AUTH_FORBIDDEN"


def test_unverified_shop_is_403_business_not_verified(client):
    class Pending:
        def get_business_access(self, business_id):
            return BusinessAccess(OWNER, "pending")

    app.dependency_overrides[deps.get_business_access_reader] = lambda: Pending()
    res = client.get(url(2), headers=HDR)
    assert res.status_code == 403 and res.json()["error"]["code"] == "BUSINESS_NOT_VERIFIED"


def test_supabase_mode_same_codes_no_network(monkeypatch):
    world = DemoWorld()
    seen = []

    def row(i):
        p = world.profiles[i]
        return {
            "id": i, "owner_id": str(uuid.UUID(int=i)), "verification_status": "verified",
            "business_name": world.names[i], "category": p.category,
            "target_customers": sorted(p.target_customers), "mood_tags": sorted(p.mood_tags),
            "hot_times": sorted(p.hot_times), "district": p.district,
        }

    def handler(req):
        seen.append((req.method, req.url.host))
        table = req.url.path.rsplit("/", 1)[-1]
        if table == "business_profiles":
            f = req.url.params["id"]
            if f.startswith("eq."):
                ids = [int(f[3:])]
            elif f.startswith("neq."):
                ids = [i for i in world.ids if i != int(f[4:])]
            else:
                ids = [int(x) for x in f[4:-1].split(",")]
            return httpx.Response(200, json=[row(i) for i in ids])
        if table == "collab_requests":
            return httpx.Response(
                200, json=[{"id": 7, "sender_business_id": 1, "receiver_business_id": 3, "status": "accepted"}]
            )
        if table == "collab_projects":
            return httpx.Response(200, json=[{"request_id": 7, "status": "in_progress"}])
        return httpx.Response(200, json=[])

    sb = SupabaseRestClient("https://x.test/rest/v1", SecretStr("dummy"), transport=httpx.MockTransport(handler))
    monkeypatch.setattr(settings, "REPO_BACKEND", "supabase")
    monkeypatch.setattr(deps, "get_supabase_client", lambda: sb)
    app.dependency_overrides[deps.get_authenticator] = lambda: Auth(OWNER)
    try:
        res = TestClient(app, raise_server_exceptions=False).get(url(2), headers=HDR)
    finally:
        app.dependency_overrides.clear()
    assert res.status_code == 200, res.text
    schema_validate(res.json())
    assert res.json()["data"]["reason_codes"] == EXPECTED_CODES[2]
    assert seen and {h for _, h in seen} == {"x.test"}  # only the injected mock transport saw requests
