"""M6-04: E-19 goes through the AI gateway and stores ideas in CollabContentRepository."""

import time
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.api import deps
from app.domain.ai import IdeaDraft, ProviderTimeout, ShopSummary
from app.domain.ai_gateway import AIGateway, DailyCallLimiter
from app.domain.auth import AuthenticatedOwner
from app.domain.collab_request import CollabType, NewCollabRequest, RequestSource, RequestStatus
from app.domain.collab_request_service import utc_now
from app.infra.memory.collab_request_repository import InMemoryCollabRequestRepository
from app.infra.memory.content_repository import InMemoryCollabContentRepository
from app.infra.memory.demo_world import DemoWorld
from app.infra.memory.project_repository import InMemoryCollabProjectRepository
from app.infra.supabase.content_repository import SupabaseCollabContentRepository
from app.main import app
from tests.contract.test_collab_content_repository_contract import FakePostgrest, rest_repo

ALICE = "11111111-1111-4111-8111-111111111111"  # owns business 1 (sender)
BOB = "22222222-2222-4222-8222-222222222222"  # owns business 3 (receiver)
STRANGER = "33333333-3333-4333-8333-333333333333"
HDR = {"Authorization": "Bearer tok"}
SENDER_NAME, RECEIVER_NAME = "SENTINEL-SENDER-NAME", "SENTINEL-RECEIVER-NAME"
CONSENT = {"consents": {"ai_external_transfer": True}}
URL = "/v1/collab-requests/{}/ideas"
THREE = [IdeaDraft(f"t{i}", f"d{i}", f"e{i}") for i in range(3)]


class Auth:
    def __init__(self, user=ALICE, meta=CONSENT):
        self.user, self.meta = user, meta

    def authenticate(self, credentials):
        return AuthenticatedOwner(owner_id=self.user, business_id=None, app_metadata=self.meta)


class StubProvider:
    def __init__(self, raises=None):
        self.raises, self.calls = raises, []

    def generate_ideas(self, sender, receiver, collaboration_types, message, *, timeout_s=7.0):
        self.calls.append((sender, receiver, collaboration_types, message))
        if self.raises:
            raise self.raises
        return THREE


@pytest.fixture
def env():
    world = DemoWorld({1: ALICE, 3: BOB})
    world.names[1], world.names[3] = SENDER_NAME, RECEIVER_NAME
    projects = InMemoryCollabProjectRepository()
    requests = InMemoryCollabRequestRepository(projects)
    contents, provider = InMemoryCollabContentRepository(), StubProvider()
    new = NewCollabRequest(1, 3, RequestSource.PROFILE, (CollabType.POP_UP,), message="hello 010-1234-5678")
    pending = requests.create(new)
    accepted = requests.create(new)
    requests.transition(accepted.id, RequestStatus.PENDING, RequestStatus.ACCEPTED, datetime.now(UTC))
    o = app.dependency_overrides
    o[deps.get_demo_world] = lambda: world
    o[deps.get_authenticator] = lambda: Auth()
    o[deps.get_ai_provider] = lambda: provider
    o[deps.get_ai_gateway] = lambda: AIGateway(DailyCallLimiter(20, utc_now), time.monotonic)
    o[deps.get_collab_repository] = lambda: requests
    o[deps.get_collab_project_repository] = lambda: projects
    o[deps.get_collab_content_repository] = lambda: contents
    yield type(
        "Env",
        (),
        {
            "provider": provider, "contents": contents, "projects": projects, "pending": pending.id,
            "accepted": accepted.id, "client": TestClient(app, raise_server_exceptions=False),
        },
    )
    o.clear()


def post(env, rid):
    return env.client.post(URL.format(rid), headers=HDR)


def err(res, status, code):
    assert res.status_code == status, res.text
    assert res.json()["error"]["code"] == code


def test_ok_three_ideas_stored_under_accepted_request(env):
    res = post(env, env.accepted)
    assert res.status_code == 201
    data = res.json()["data"]
    stored = env.contents.list_ideas(env.accepted)
    assert [i["idea_id"] for i in data["ideas"]] == [i.id for i in stored] and len(stored) == 3
    assert data["ideas"][0] == {"idea_id": stored[0].id, "title": "t0", "description": "d0", "expected_effect": "e0"}
    assert data["ai_generated"] is True
    assert env.projects.get_by_request(env.accepted) is not None


def test_ok_has_disclosure_field(env):
    from app.core.constants import AI_DISCLOSURE_TEXT

    data = post(env, env.accepted).json()["data"]
    assert data["ai_generated"] is True
    assert data["disclosure"] and data["disclosure"] == AI_DISCLOSURE_TEXT


def test_pending_409(env):
    err(post(env, env.pending), 409, "REQUEST_INVALID_STATE")
    assert env.provider.calls == []


def test_non_participant_403(env):
    app.dependency_overrides[deps.get_authenticator] = lambda: Auth(STRANGER)
    err(post(env, env.accepted), 403, "AUTH_FORBIDDEN")
    assert env.provider.calls == []


def test_consent_missing_403(env):
    app.dependency_overrides[deps.get_authenticator] = lambda: Auth(ALICE, {})
    err(post(env, env.accepted), 403, "CONSENT_REQUIRED")
    assert env.provider.calls == []


def test_limit_429(env):
    app.dependency_overrides[deps.get_ai_gateway] = lambda: AIGateway(DailyCallLimiter(0, utc_now), time.monotonic)
    err(post(env, env.accepted), 429, "AI_LIMIT_EXCEEDED")
    assert env.provider.calls == [] and env.contents.list_ideas(env.accepted) == []


def test_provider_timeout_maps_and_stores_nothing(env):
    env.provider.raises = ProviderTimeout()
    err(post(env, env.accepted), 504, "AI_TIMEOUT")
    assert env.contents.list_ideas(env.accepted) == []


def test_provider_gets_summaries_types_and_message_only(env):
    post(env, env.accepted)
    (sender, receiver, types, message), *_ = env.provider.calls
    assert isinstance(sender, ShopSummary) and isinstance(receiver, ShopSummary)
    assert types == ("pop_up",) and message == "hello 010-1234-5678"  # masked inside the provider
    seen = repr(env.provider.calls)
    assert SENDER_NAME not in seen and RECEIVER_NAME not in seen


def test_anthropic_prompt_has_summaries_and_sanitized_message_only():
    import json

    import httpx
    from pydantic import SecretStr

    from app.infra.anthropic_ai import AnthropicAIProvider

    seen = []

    def handle(req):
        seen.append(req)
        ideas = [{"title": "a", "description": "b", "expected_effect": "c"}] * 3
        text = json.dumps({"ideas": ideas})
        return httpx.Response(200, json={"stop_reason": "end_turn", "content": [{"type": "text", "text": text}]})

    p = AnthropicAIProvider(SecretStr("k"), "m", transport=httpx.MockTransport(handle))
    shop = ShopSummary("cafe", "Mapo", "20s", ("cozy",), ("evening",))
    assert len(p.generate_ideas(shop, shop, ("pop_up",), "call 010-1234-5678")) == 3
    prompt = json.loads(seen[0].content)["messages"][0]["content"]
    assert "[전화번호]" in prompt and "1234" not in prompt and "pop_up" in prompt and "cafe" in prompt
    p.generate_ideas(shop, shop, ("pop_up",), None)
    assert "요청 메시지" not in json.loads(seen[1].content)["messages"][0]["content"]


def test_project_missing_500(env):
    app.dependency_overrides[deps.get_collab_project_repository] = lambda: InMemoryCollabProjectRepository()
    err(post(env, env.accepted), 500, "INTERNAL_ERROR")
    assert env.provider.calls == []


def test_supabase_mode_posts_collab_idea_batch(env):
    fake = FakePostgrest()
    repo = rest_repo(fake)
    assert isinstance(repo, SupabaseCollabContentRepository)
    app.dependency_overrides[deps.get_collab_content_repository] = lambda: repo
    assert post(env, env.accepted).status_code == 201
    posts = [c for c in fake.calls if c.method == "POST" and c.url.path.endswith("/collab_contents")]
    assert len(posts) == 1
    assert len(fake.rows) == 3 and {r["content_type"] for r in fake.rows} == {"collab_idea"}
    assert {r["collab_request_id"] for r in fake.rows} == {env.accepted}


def test_memory_accept_project_matches_e14_response():
    from app.api.deps import (
        _memory_collab_repository,
        _memory_projects,
        get_collab_project_repository,
    )

    _memory_projects.cache_clear()
    _memory_collab_repository.cache_clear()
    repo = _memory_collab_repository()
    r = repo.create(NewCollabRequest(1, 3, RequestSource.PROFILE, (CollabType.POP_UP,)))
    repo.transition(r.id, RequestStatus.PENDING, RequestStatus.ACCEPTED, datetime.now(UTC))
    assert get_collab_project_repository().get_by_request(r.id).id == repo.find_project_id(r.id)
    _memory_projects.cache_clear()
    _memory_collab_repository.cache_clear()
