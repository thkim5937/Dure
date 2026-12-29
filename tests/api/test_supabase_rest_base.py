"""M8-01: every demo endpoint reaches PostgREST under /rest/v1 when SUPABASE_URL is the bare project URL.

The REST client comes from deps (not built here); only the httpx transport is faked, so a missing
/rest/v1 in the derived base URL (the 11/30 bug) fails every endpoint, not just one adapter test.
"""

import json
import re
import time
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api import deps
from app.core.config import settings
from app.domain.ai_gateway import AIGateway, DailyCallLimiter
from app.domain.auth import AuthenticatedOwner
from app.domain.collab_request_service import utc_now
from app.infra.fake_ai import FakeAIProvider
from app.infra.memory.demo_world import DemoWorld
from app.main import app

BARE_URL = "https://proj.test"  # no /rest/v1
HDR = {"Authorization": "Bearer tok"}
CONSENT = {"consents": {"ai_external_transfer": True}}
NOW = "2026-12-01T09:00:00+00:00"


def owner(i):
    return str(uuid.UUID(int=i))  # DemoWorld's default owner of business i


class Auth:
    def __init__(self, user):
        self.user = user

    def authenticate(self, credentials):
        return AuthenticatedOwner(owner_id=self.user, business_id=None, app_metadata=CONSENT)


def _ints(text):
    return [int(x) for x in re.findall(r"\d+", text)]


class FakeRest:
    """Stateful in-memory PostgREST: just enough filters for the nine demo endpoints."""

    def __init__(self, statuses=None):
        world = DemoWorld()
        statuses = statuses or {}
        self.requests: list[httpx.Request] = []
        self.rows: dict[str, list[dict]] = {
            "business_profiles": [
                {
                    "id": i, "owner_id": owner(i), "verification_status": statuses.get(i, "verified"),
                    "business_name": world.names[i], "category": p.category,
                    "target_customers": sorted(p.target_customers), "mood_tags": sorted(p.mood_tags),
                    "hot_times": sorted(p.hot_times), "district": p.district,
                }
                for i, p in world.profiles.items()
            ],
            "business_photos": [], "collab_posts": [], "collab_requests": [],
            "collab_projects": [], "collab_matches": [], "collab_contents": [],
        }
        self.post_hook = {}  # table -> callable(row) run after each insert (a DB trigger)

    # -- seeding helpers ------------------------------------------------------------------
    def seed_request(self, rid, sender, receiver, status):
        self.rows["collab_requests"].append({
            "id": rid, "sender_business_id": sender, "receiver_business_id": receiver, "source": "profile",
            "status": status, "collaboration_types": ["other"], "responded_at": None, "message": None,
        })

    def seed_project(self, rid, request_id, stage="planning"):
        self.rows["collab_projects"].append({"id": rid, "request_id": request_id, "status": "in_progress", "stage": stage})

    def seed_idea(self, cid, request_id, selected=False):
        self.rows["collab_contents"].append({
            "id": cid, "collab_request_id": request_id, "content_type": "collab_idea", "title": "t",
            "idea_text": "d", "is_selected": selected, "created_at": NOW,
        })

    # -- transport --------------------------------------------------------------------------
    def __call__(self, self_transport, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        table = request.url.path.rsplit("/", 1)[-1]
        if request.method == "POST" and table == "nook_select_collab_idea":
            return self.on_select_idea(request)
        rows = self.rows[table]
        q = dict(request.url.params)
        if request.method == "GET":
            return httpx.Response(200, json=self._select(rows, q), request=request)
        if request.method == "POST":
            return self.on_post(table, rows, request)
        assert request.method == "PATCH", request.method
        hit = self._filter(rows, q)
        values = json.loads(request.content)
        for r in hit:
            r.update(values)
            if table == "collab_requests" and values.get("status") == "accepted":  # DB trigger
                self.seed_project(len(self.rows["collab_projects"]) + 1, r["id"])
        return httpx.Response(200, json=hit, request=request)

    def on_select_idea(self, request):
        args = json.loads(request.content)
        ideas = [r for r in self.rows["collab_contents"]
                 if r["collab_request_id"] == args["p_request_id"] and r["content_type"] == "collab_idea"]
        target = next((r for r in ideas if r["id"] == args["p_idea_id"]), None)
        if target is None:
            return httpx.Response(200, json={"result": "not_found"}, request=request)
        for r in ideas:
            r["is_selected"] = r is target
        keys = ("id", "collab_request_id", "title", "idea_text", "is_selected")
        return httpx.Response(200, json={"result": "ok"} | {k: target[k] for k in keys}, request=request)

    def on_post(self, table, rows, request):
        body = json.loads(request.content)
        out = []
        for data in body if isinstance(body, list) else [body]:
            row = {**data, "id": len(rows) + 1, "created_at": NOW, "is_selected": False, "responded_at": None}
            rows.append(row)
            out.append(row)
        return httpx.Response(201, json=out, request=request)

    def _select(self, rows, q):
        hit = self._filter(rows, q)
        if "desc" in q.get("order", ""):
            hit = sorted(hit, key=lambda r: r["id"], reverse=True)
        return hit[: int(q["limit"])] if "limit" in q else hit

    def _filter(self, rows, q):
        for key, val in q.items():
            if key in ("select", "order", "limit"):
                continue
            rows = [r for r in rows if self._ok(r, key, val)]
        return rows

    @staticmethod
    def _ok(row, key, val):
        if key == "or":
            nums = _ints(val)
            if val.startswith("(and("):  # the pair lookup: either direction
                a, b = nums[0], nums[1]
                return (row["sender_business_id"], row["receiver_business_id"]) in ((a, b), (b, a))
            return nums[0] in (row["sender_business_id"], row["receiver_business_id"])
        have = row["match_reason"]["list_id"] if key == "match_reason->>list_id" else row.get(key)
        op, _, arg = val.partition(".")
        if op == "eq":
            return str(have) == arg or (isinstance(have, bool) and str(have).lower() == arg)
        if op == "neq":
            return str(have) != arg
        if op == "in":
            return str(have) in arg.strip("()").split(",")
        if op == "is":
            return str(have).lower() == arg
        raise AssertionError(f"unsupported filter {key}={val}")


@pytest.fixture
def supabase(monkeypatch):
    def make(statuses=None):
        fake = FakeRest(statuses)
        monkeypatch.setattr(httpx.HTTPTransport, "handle_request", lambda _self, request: fake(None, request))
        return fake

    for f in (deps.get_demo_world, deps._client_for):
        f.cache_clear()
    monkeypatch.setattr(settings, "REPO_BACKEND", "supabase")
    monkeypatch.setattr(settings, "SUPABASE_URL", BARE_URL)
    monkeypatch.setattr(settings, "SUPABASE_SERVICE_ROLE_KEY", SecretStr("dummy-service-key"))
    o = app.dependency_overrides
    o[deps.get_ai_provider] = lambda: FakeAIProvider()
    o[deps.get_ai_gateway] = lambda: AIGateway(DailyCallLimiter(20, utc_now), time.monotonic)
    yield make
    o.clear()
    for f in (deps.get_demo_world, deps._client_for):
        f.cache_clear()


def call(user, method, path, body=None):
    app.dependency_overrides[deps.get_authenticator] = lambda: Auth(owner(user))
    return TestClient(app, raise_server_exceptions=False).request(method, path, json=body, headers=HDR)


E13 = {"sender_business_id": 1, "receiver_business_id": 3, "source": "profile", "collaboration_types": ["other"]}
E18 = {"sender_business_id": 1, "receiver_business_id": 2, "collaboration_types": ["other"]}


def seed_all(fake):
    fake.seed_request(1, 1, 2, "pending")  # E-14 target (receiver = business 2)
    fake.seed_request(2, 1, 2, "accepted")  # E-19/E-21/E-22 target
    fake.seed_project(1, 2)
    fake.seed_idea(1, 2, selected=True)  # selected idea: E-21 re-select and E-22 both work


# name, caller business owner, method, path, body, contract success status
CASES = [
    ("E-10", 1, "POST", "/v1/recommendations?business_id=1", None, 200),
    ("E-11", 1, "GET", "/v1/recommendations?business_id=1", None, 200),
    ("E-12", 1, "GET", "/v1/businesses/4/match-reasons?business_id=1", None, 200),
    ("E-13", 1, "POST", "/v1/collab-requests", E13, 201),
    ("E-14", 2, "POST", "/v1/collab-requests/1/accept", None, 200),
    ("E-18", 1, "POST", "/v1/ai/request-message", E18, 200),
    ("E-19", 1, "POST", "/v1/collab-requests/2/ideas", None, 201),
    ("E-21", 1, "POST", "/v1/collab-requests/2/ideas/1/select", None, 200),
    ("E-22", 1, "POST", "/v1/collab-requests/2/contents", {"format": "post"}, 201),
]


@pytest.mark.parametrize("name, user, method, path, body, expected", CASES, ids=[c[0] for c in CASES])
def test_endpoint_hits_rest_v1_and_succeeds(supabase, name, user, method, path, body, expected):
    fake = supabase()
    seed_all(fake)
    res = call(user, method, path, body)
    assert res.status_code == expected, res.text
    assert fake.requests, "no PostgREST request captured"
    assert all(r.url.path.startswith("/rest/v1/") for r in fake.requests), [r.url.path for r in fake.requests]
    assert all(r.url.host == "proj.test" for r in fake.requests)


def _sent_headers(key):
    from app.infra.supabase_rest import SupabaseRestClient

    seen = {}

    def handler(request):
        seen.update(request.headers)
        return httpx.Response(200, json=[])

    SupabaseRestClient(BARE_URL + "/rest/v1", SecretStr(key), transport=httpx.MockTransport(handler)).select("t")
    return seen


def test_sb_secret_key_sent_on_apikey_header_only():
    h = _sent_headers("sb_secret_fake_key_for_tests")
    assert h["apikey"] == "sb_secret_fake_key_for_tests"
    assert "authorization" not in h


def test_legacy_jwt_key_keeps_apikey_and_bearer_headers():
    h = _sent_headers("fake.legacy.jwt")
    assert h["apikey"] == "fake.legacy.jwt"
    assert h["authorization"] == "Bearer fake.legacy.jwt"
