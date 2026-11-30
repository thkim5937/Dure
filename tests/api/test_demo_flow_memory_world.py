"""M6-04: the whole memory-mode demo on the real DemoWorld, repositories and caches (no reader/snapshot overrides)."""

import pytest
from fastapi.testclient import TestClient

from app.api import deps
from app.core.config import settings
from app.domain.auth import AuthenticatedOwner
from app.main import app

ALICE = "11111111-1111-4111-8111-111111111111"  # owns business 1
BOB = "22222222-2222-4222-8222-222222222222"  # owns business 2
HDR = {"Authorization": "Bearer tok"}
CONSENT = {"consents": {"ai_external_transfer": True}}
CACHES = (
    deps.get_demo_world, deps.get_recommendation_store, deps._memory_snapshots, deps._memory_projects,
    deps._memory_collab_repository, deps._memory_content, deps.get_content_store,
)


class Auth:
    def __init__(self):
        self.user = ALICE

    def authenticate(self, credentials):
        return AuthenticatedOwner(owner_id=self.user, business_id=None, app_metadata=CONSENT)


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setattr(settings, "MEMORY_DEMO_OWNERS", f"1:{ALICE},2:{BOB}")
    for c in CACHES:
        c.cache_clear()
    auth = Auth()
    app.dependency_overrides[deps.get_authenticator] = lambda: auth
    yield auth, TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()
    for c in CACHES:
        c.cache_clear()


def test_recommend_request_accept_ideas_select_content(api):
    auth, client = api

    def call(method, path, expect, **kw):
        res = client.request(method, path, headers=HDR, **kw)
        assert res.status_code == expect, res.text
        return res.json()

    snap = call("POST", "/v1/recommendations?business_id=1", 200)["data"]
    match_id = next(i["match_id"] for i in snap["items"] if i["business_id"] == 2)
    body = {"sender_business_id": 1, "receiver_business_id": 2, "source": "ai_recommendation",
            "match_id": match_id, "collaboration_types": ["joint_product"]}
    rid = call("POST", "/v1/collab-requests", 201, json=body)["data"]["request_id"]
    auth.user = BOB
    project_id = call("POST", f"/v1/collab-requests/{rid}/accept", 200)["data"]["project_id"]
    assert deps.get_collab_project_repository().get_by_request(rid).id == project_id
    auth.user = ALICE
    ideas = call("POST", f"/v1/collab-requests/{rid}/ideas", 201)["data"]["ideas"]
    assert len(ideas) == 3
    first = ideas[0]["idea_id"]
    call("POST", f"/v1/collab-requests/{rid}/ideas/{first}/select", 200)
    assert deps.get_collab_project_repository().get_by_request(rid).stage == "idea_ready"
    content = call("POST", f"/v1/collab-requests/{rid}/contents", 201, json={"format": "post"})["data"]
    assert content["hashtags"]
    assert deps.get_collab_project_repository().get_by_request(rid).stage == "content_ready"

    # fixture: shop 3 has an in-progress pair with 1 (and so is not in the snapshot): a profile request conflicts
    body3 = {"sender_business_id": 1, "receiver_business_id": 3, "source": "profile",
             "collaboration_types": ["joint_product"]}
    assert client.post("/v1/collab-requests", headers=HDR, json=body3).status_code == 409
