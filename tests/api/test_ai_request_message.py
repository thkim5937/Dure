"""M6-03: E-18 goes through the AI gateway with allowlisted ShopSummary values only."""

import copy
import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api import deps
from app.domain.ai import ProviderTimeout, ShopSummary
from app.domain.ai_gateway import AIGateway, DailyCallLimiter
from app.domain.auth import AuthenticatedOwner
from app.domain.collab_request_service import utc_now
from app.infra.anthropic_ai import AnthropicAIProvider
from app.infra.memory.collab_request_repository import InMemoryCollabRequestRepository
from app.infra.memory.content_store import InMemoryContentStore
from app.infra.memory.demo_world import DemoWorld
from app.infra.memory.recommendation_store import InMemoryRecommendationStore
from app.main import app

ALICE = "11111111-1111-4111-8111-111111111111"  # owns business 1 (sender)
SENDER_NAME, RECEIVER_NAME = "SENTINEL-SENDER-NAME", "SENTINEL-RECEIVER-NAME"
HDR = {"Authorization": "Bearer tok"}
BODY = {"sender_business_id": 1, "receiver_business_id": 3, "collaboration_types": ["pop_up"]}
URL = "/v1/ai/request-message"


class Auth:
    def __init__(self, meta):
        self.meta = meta

    def authenticate(self, credentials):
        return AuthenticatedOwner(owner_id=ALICE, business_id=None, app_metadata=self.meta)


class StubProvider:
    def __init__(self, result="안녕하세요", raises=None):
        self.result, self.raises, self.calls = result, raises, []

    def generate_request_message(self, sender, receiver, collaboration_types, *, timeout_s=7.0):
        self.calls.append((sender, receiver, collaboration_types))
        if self.raises:
            raise self.raises
        return self.result


@pytest.fixture
def env():
    world = DemoWorld({1: ALICE})
    world.names[1], world.names[3] = SENDER_NAME, RECEIVER_NAME
    repos = {
        "collab": InMemoryCollabRequestRepository(),
        "content": InMemoryContentStore(),
        "recs": InMemoryRecommendationStore(world, utc_now),
    }
    provider = StubProvider()
    o = app.dependency_overrides
    o[deps.get_demo_world] = lambda: world
    o[deps.get_authenticator] = lambda: Auth({"consents": {"ai_external_transfer": True}})
    o[deps.get_ai_provider] = lambda: provider
    o[deps.get_ai_gateway] = lambda: AIGateway(DailyCallLimiter(20, utc_now), time.monotonic)
    o[deps.get_collab_repository] = lambda: repos["collab"]
    o[deps.get_content_store] = lambda: repos["content"]
    o[deps.get_recommendation_store] = lambda: repos["recs"]
    yield type("Env", (), {"provider": provider, "repos": repos, "client": TestClient(app, raise_server_exceptions=False)})
    o.clear()


def post(env, body=BODY):
    return env.client.post(URL, headers=HDR, json=body)


def err(res, status, code):
    assert res.status_code == status, res.text
    assert res.json()["error"]["code"] == code


def test_ok_shape(env):
    res = post(env)
    assert res.status_code == 200
    d = res.json()["data"]
    assert d["draft"] == "안녕하세요" and d["ai_generated"] is True and d["disclosure"]


def test_provider_gets_shop_summaries_only(env):
    post(env)
    (sender, receiver, types), = env.provider.calls
    assert isinstance(sender, ShopSummary) and isinstance(receiver, ShopSummary) and types == ("pop_up",)
    seen = repr(env.provider.calls)
    for sentinel in (SENDER_NAME, RECEIVER_NAME, "@", "010", "사업자"):
        assert sentinel not in seen
    profiles = DemoWorld().profiles
    assert sender.category == profiles[1].category and receiver.district == profiles[3].district
    assert sender.intro is None


def test_receiver_missing_404(env):
    err(post(env, {**BODY, "receiver_business_id": 999}), 404, "NOT_FOUND")
    assert env.provider.calls == []


def test_consent_missing_403(env):
    app.dependency_overrides[deps.get_authenticator] = lambda: Auth({})
    err(post(env), 403, "CONSENT_REQUIRED")
    assert env.provider.calls == []


def test_limit_reached_429(env):
    gw = AIGateway(DailyCallLimiter(1, utc_now), time.monotonic)
    app.dependency_overrides[deps.get_ai_gateway] = lambda: gw
    assert post(env).status_code == 200
    err(post(env), 429, "AI_LIMIT_EXCEEDED")


def test_provider_timeout_twice_504(env):
    env.provider.raises = ProviderTimeout("slow")
    err(post(env), 504, "AI_TIMEOUT")
    assert len(env.provider.calls) == 2


def test_empty_draft_500(env):
    env.provider.result = "   "
    err(post(env), 500, "INTERNAL_ERROR")


def test_nothing_written(env):
    def data(repo):  # stored data only: no counters, world or clock
        return {k: v for k, v in vars(repo).items() if isinstance(v, (dict, list, set, int))}

    before = copy.deepcopy({k: data(r) for k, r in env.repos.items()})
    assert post(env).status_code == 200
    assert {k: data(r) for k, r in env.repos.items()} == before


def test_anthropic_request_body_has_no_business_name():
    seen = []

    def handler(request):
        seen.append(request.content.decode())
        text = json.dumps({"draft": "hi"})
        return httpx.Response(200, json={"stop_reason": "end_turn", "content": [{"type": "text", "text": text}]})

    p = AnthropicAIProvider(SecretStr("sk-test"), "m", transport=httpx.MockTransport(handler))
    s = ShopSummary("cafe", "Mapo", "20s", ("cozy",), ("evening",), "call 010-1234-5678")
    assert p.generate_request_message(s, s, ("pop_up",)) == "hi"
    body = seen[0]
    for leaked in (SENDER_NAME, RECEIVER_NAME, "010-1234-5678"):
        assert leaked not in body
    assert "cafe" in body and "[전화번호]" in body
