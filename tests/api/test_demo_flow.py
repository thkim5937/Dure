import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from app.api.deps import (
    get_authenticator,
    get_candidate_reader,
    get_clock,
    get_collab_content_repository,
    get_collab_project_repository,
    get_collab_repository,
    get_content_store,
    get_demo_world,
    get_recommendation_store,
)
from app.domain.auth import AuthenticatedOwner, AuthenticationFailed
from app.infra.memory.collab_request_repository import InMemoryCollabRequestRepository
from app.infra.memory.content_repository import InMemoryCollabContentRepository
from app.infra.memory.content_store import InMemoryContentStore
from app.infra.memory.demo_world import DemoWorld
from app.infra.memory.project_repository import InMemoryCollabProjectRepository
from app.infra.memory.recommendation_store import InMemoryRecommendationStore
from app.main import app
from tests.api.test_collab_request_routes import NOW, NoHistoryCandidates
from tools.mock_server import SPEC

ALICE = "11111111-1111-4111-8111-111111111111"  # owns business 1 (sender)
BOB = "22222222-2222-4222-8222-222222222222"  # owns business 3 (receiver)
STRANGER = "33333333-3333-4333-8333-333333333333"
HDR = {"Authorization": "Bearer tok"}
CONSENT = {"consents": {"ai_external_transfer": True}}


class Auth:
    def __init__(self, user, meta):
        self.user, self.meta = user, meta

    def authenticate(self, credentials):
        if credentials != "tok":
            raise AuthenticationFailed("bad")
        return AuthenticatedOwner(owner_id=self.user, business_id=None, app_metadata=self.meta)


class Api:
    def __init__(self):
        self.client = TestClient(app, raise_server_exceptions=False)
        self.as_user(ALICE)

    def as_user(self, user, meta=CONSENT):
        app.dependency_overrides[get_authenticator] = lambda: Auth(user, meta)
        return self

    def call(self, method, path, expect, **kw):
        res = self.client.request(method, path, headers=HDR, **kw)
        assert res.status_code == expect, res.text
        if expect < 300:
            op = SPEC["paths"][_spec_path(path)][method.lower()]
            schema = op["responses"][str(expect)]["content"]["application/json"]["schema"]
            Draft202012Validator({**schema, "components": SPEC["components"]}).validate(res.json())
        return res.json()


def _spec_path(path):
    parts = path.split("?")[0].split("/")
    if parts[:3] == ["", "v1", "businesses"]:
        return "/v1/businesses/{id}/match-reasons"
    if "ideas" in parts and parts[-1] == "select":
        return "/v1/collab-requests/{id}/ideas/{idea_id}/select"
    if parts[1:3] == ["v1", "collab-requests"] and len(parts) > 4:
        return "/v1/collab-requests/{id}/" + "/".join(parts[4:])
    if parts[-2:] == ["collab-requests", "accept"]:
        return path
    if len(parts) == 5 and parts[-1] == "accept":
        return "/v1/collab-requests/{id}/accept"
    return "/".join(parts)


@pytest.fixture
def api():
    world = DemoWorld({1: ALICE, 3: BOB})
    projects = InMemoryCollabProjectRepository()
    repo, content = InMemoryCollabRequestRepository(projects), InMemoryContentStore()
    recs = InMemoryRecommendationStore(world, lambda: NOW)
    app.dependency_overrides[get_demo_world] = lambda: world
    app.dependency_overrides[get_collab_repository] = lambda: repo
    ideas = InMemoryCollabContentRepository()
    app.dependency_overrides[get_collab_project_repository] = lambda: projects
    app.dependency_overrides[get_collab_content_repository] = lambda: ideas
    app.dependency_overrides[get_content_store] = lambda: content
    app.dependency_overrides[get_recommendation_store] = lambda: recs
    app.dependency_overrides[get_clock] = lambda: lambda: NOW
    app.dependency_overrides[get_candidate_reader] = lambda: NoHistoryCandidates()
    yield Api()
    app.dependency_overrides.clear()


def no_score(node):
    if isinstance(node, dict):
        return all("score" not in k and no_score(v) for k, v in node.items())
    if isinstance(node, list):
        return all(no_score(v) for v in node)
    return True


def new_request(api, accept=False):
    body = {"sender_business_id": 1, "receiver_business_id": 3, "source": "profile",
            "collaboration_types": ["joint_product"]}
    rid = api.call("POST", "/v1/collab-requests", 201, json=body)["data"]["request_id"]
    if accept:
        api.as_user(BOB).call("POST", f"/v1/collab-requests/{rid}/accept", 200)
        api.as_user(ALICE)
    return rid


def test_full_demo_flow(api):
    empty = api.call("GET", "/v1/recommendations?business_id=1", 200)["data"]
    assert empty["empty_reason"] == "no_list_yet" and empty["items"] == []
    snap = api.call("POST", "/v1/recommendations?business_id=1", 200)["data"]
    assert [i["rank"] for i in snap["items"]] == [1, 2, 3]
    assert 1 not in {i["business_id"] for i in snap["items"]}
    assert api.call("GET", "/v1/recommendations?business_id=1", 200)["data"] == snap
    assert no_score(snap) and no_score(empty)
    reasons = api.call("GET", "/v1/businesses/3/match-reasons?business_id=1", 200)
    assert reasons["data"]["reason_codes"] and no_score(reasons)
    draft = api.call(
        "POST", "/v1/ai/request-message", 200,
        json={"sender_business_id": 1, "receiver_business_id": 3, "collaboration_types": ["pop_up"]},
    )["data"]
    assert draft["ai_generated"] is True and draft["disclosure"] == "AI가 생성한 내용입니다"
    rid = new_request(api, accept=True)
    ideas = api.call("POST", f"/v1/collab-requests/{rid}/ideas", 201)["data"]["ideas"]
    assert len(ideas) == 3
    first, second = ideas[0]["idea_id"], ideas[1]["idea_id"]
    sel = api.call("POST", f"/v1/collab-requests/{rid}/ideas/{first}/select", 200)["data"]
    assert sel == {"idea_id": first, "is_selected": True, "stage": "idea_ready"}
    api.call("POST", f"/v1/collab-requests/{rid}/ideas/{second}/select", 200)
    content = api.call("POST", f"/v1/collab-requests/{rid}/contents", 201, json={"format": "post"})
    assert content["data"]["hashtags"] and content["data"]["ai_generated"] is True


def test_content_before_selection_is_409(api):
    rid = new_request(api, accept=True)
    api.call("POST", f"/v1/collab-requests/{rid}/ideas", 201)
    api.call("POST", f"/v1/collab-requests/{rid}/contents", 409, json={"format": "post"})


def test_ideas_on_pending_request_is_409(api):
    rid = new_request(api)
    res = api.call("POST", f"/v1/collab-requests/{rid}/ideas", 409)
    assert res["error"]["code"] == "REQUEST_INVALID_STATE"


def test_non_participant_is_403_and_missing_request_404(api):
    rid = new_request(api, accept=True)
    api.as_user(STRANGER)
    assert api.call("POST", f"/v1/collab-requests/{rid}/ideas", 403)["error"]["code"] == "AUTH_FORBIDDEN"
    api.call("POST", f"/v1/collab-requests/{rid}/ideas/1/select", 403)
    api.call("POST", f"/v1/collab-requests/{rid}/contents", 403, json={"format": "post"})
    api.call("POST", "/v1/collab-requests/999/ideas", 404)


def test_ai_without_consent_is_403(api):
    rid = new_request(api, accept=True)
    api.as_user(ALICE, {})
    body = {"sender_business_id": 1, "receiver_business_id": 3, "collaboration_types": ["other"]}
    for method, path, kw in [
        ("POST", "/v1/ai/request-message", {"json": body}),
        ("POST", f"/v1/collab-requests/{rid}/ideas", {}),
        ("POST", f"/v1/collab-requests/{rid}/contents", {"json": {"format": "post"}}),
    ]:
        assert api.call(method, path, 403, **kw)["error"]["code"] == "CONSENT_REQUIRED"


def test_business_not_owned_is_403(api):
    for method, path in [
        ("POST", "/v1/recommendations?business_id=2"),
        ("GET", "/v1/recommendations?business_id=2"),
        ("GET", "/v1/businesses/3/match-reasons?business_id=2"),
    ]:
        assert api.call(method, path, 403)["error"]["code"] == "AUTH_FORBIDDEN"
    body = {"sender_business_id": 2, "receiver_business_id": 3, "collaboration_types": ["other"]}
    api.call("POST", "/v1/ai/request-message", 403, json=body)
