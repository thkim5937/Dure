"""M3-07: REPO_BACKEND picks memory or Supabase REST repositories. No network, dummy keys only."""

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from app.api import deps
from app.core.config import Settings, settings
from app.domain.recommendation_v12 import PairHistory
from app.infra.auth.supabase_authenticator import SupabaseAuthenticator
from app.infra.auth.supabase_jwt import SupabaseJwtVerifier
from app.infra.memory.business_access import InMemoryBusinessAccess  # noqa: F401  (import check)
from app.infra.memory.candidate_reader import InMemoryCandidateReader
from app.infra.memory.collab_request_repository import InMemoryCollabRequestRepository
from app.infra.memory.content_repository import InMemoryCollabContentRepository
from app.infra.memory.demo_world import DemoWorld
from app.infra.memory.project_repository import InMemoryCollabProjectRepository
from app.infra.memory.recommendation_snapshot_repository import (
    InMemoryRecommendationSnapshotRepository,
)
from app.infra.supabase.business_ownership import SupabaseBusinessOwnership
from app.infra.supabase.candidate_reader import SupabaseCandidateReader
from app.infra.supabase.collab_request_repository import SupabaseCollabRequestRepository
from app.infra.supabase.content_repository import SupabaseCollabContentRepository
from app.infra.supabase.project_repository import SupabaseCollabProjectRepository
from app.infra.supabase.recommendation_snapshot_repository import (
    SupabaseRecommendationSnapshotRepository,
)
from app.infra.supabase_rest import SupabaseRestClient
from app.main import app
from tests.api.test_supabase_bearer_flow import (
    AUDIENCE,
    ISSUER,
    USER_ID,
    FakeKeyProvider,
    make_token,
)

OTHER = "99999999-2222-4333-8444-555555555555"
URL = "https://example.test"


def _clear():
    for f in (deps.get_demo_world, deps._client_for, deps._memory_collab_repository,
              deps._memory_snapshots, deps._memory_content, deps._memory_projects):
        f.cache_clear()


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    _clear()
    # nothing in this file may reach a socket
    def no_send(*a, **k):
        raise AssertionError("network request attempted")
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", no_send)
    yield
    app.dependency_overrides.clear()
    _clear()


@pytest.fixture
def supabase(monkeypatch):
    monkeypatch.setattr(settings, "REPO_BACKEND", "supabase")
    monkeypatch.setattr(settings, "SUPABASE_URL", URL)
    monkeypatch.setattr(settings, "SUPABASE_SERVICE_ROLE_KEY", SecretStr("dummy-service-key"))


def test_memory_mode_providers():
    w = DemoWorld()
    assert isinstance(deps.get_collab_repository(), InMemoryCollabRequestRepository)
    assert deps.get_collab_repository() is deps.get_collab_repository()
    assert deps.get_business_access_reader(w) is w and deps.get_business_ownership(w) is w
    assert isinstance(deps.get_candidate_reader(w), InMemoryCandidateReader)
    assert isinstance(deps.get_snapshot_repository(), InMemoryRecommendationSnapshotRepository)
    assert isinstance(deps.get_collab_content_repository(), InMemoryCollabContentRepository)
    assert isinstance(deps.get_collab_project_repository(), InMemoryCollabProjectRepository)
    assert deps.get_collab_project_repository() is deps.get_collab_project_repository()


def test_memory_candidate_reader_serves_demo_world():
    r = InMemoryCandidateReader(DemoWorld())
    assert r.load_profile(11) is None and r.load_profile(1).id == 1
    cands, history = r.load_candidates(1)
    assert [c.id for c in cands] == list(range(2, 11))
    # M4-01: memory world now carries the SEED_demo pair history (shop 3 in progress); previously empty in M3-07.
    assert history == {3: PairHistory(("accepted",), "in_progress")}


def test_supabase_mode_providers_share_one_client(supabase, monkeypatch):
    monkeypatch.setattr(settings, "MEMORY_DEMO_OWNERS", "not-a-valid-entry")  # must be ignored
    w = deps.get_demo_world()  # would raise ValueError if parsed
    assert w.get_business_access(1).owner_id != USER_ID
    client = deps.get_supabase_client()
    assert isinstance(client, SupabaseRestClient) and deps.get_supabase_client() is client
    expected = [
        (deps.get_collab_repository(), SupabaseCollabRequestRepository),
        (deps.get_business_access_reader(w), SupabaseBusinessOwnership),
        (deps.get_business_ownership(w), SupabaseBusinessOwnership),
        (deps.get_candidate_reader(w), SupabaseCandidateReader),
        (deps.get_snapshot_repository(), SupabaseRecommendationSnapshotRepository),
        (deps.get_collab_content_repository(), SupabaseCollabContentRepository),
        (deps.get_collab_project_repository(), SupabaseCollabProjectRepository),
    ]
    for provided, cls in expected:
        assert type(provided) is cls and provided._client is client


def test_supabase_mode_without_keys_still_fails_fast(monkeypatch):
    for k in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(ValidationError, match="SUPABASE_URL"):
        Settings(_env_file=None, REPO_BACKEND="supabase", SUPABASE_SERVICE_ROLE_KEY="k")
    with pytest.raises(ValidationError, match="SUPABASE_SERVICE_ROLE_KEY"):
        Settings(_env_file=None, REPO_BACKEND="supabase", SUPABASE_URL=URL)


def test_anthropic_starts_in_supabase_mode(supabase, monkeypatch):
    monkeypatch.setattr(settings, "AI_BACKEND", "anthropic")
    with TestClient(app):
        pass


def test_health_in_supabase_mode(supabase):
    with TestClient(app) as c:
        assert c.get("/health").status_code == 200


# --- guarded endpoint (E-11 GET) in both modes -------------------------------------------------

OWNED = {1: USER_ID, 2: OTHER}  # business 99 does not exist


def _rest_handler(request: httpx.Request) -> httpx.Response:
    assert request.url.path.endswith("/business_profiles")
    bid = int(request.url.params["id"].removeprefix("eq."))
    rows = [{"id": bid, "owner_id": OWNED[bid], "verification_status": "verified"}] if bid in OWNED else []
    return httpx.Response(200, json=rows)


@pytest.fixture
def authed():
    key = ec.generate_private_key(ec.SECP256R1())
    verifier = SupabaseJwtVerifier(ISSUER, AUDIENCE, FakeKeyProvider(key.public_key()))
    app.dependency_overrides[deps.get_authenticator] = lambda: SupabaseAuthenticator(verifier)
    return {"Authorization": f"Bearer {make_token(key)}"}


def _outcomes(headers):
    with TestClient(app) as c:
        return [c.get(f"/v1/recommendations?business_id={b}", headers=headers).status_code for b in (1, 2, 99)]


def test_guard_outcomes_memory_mode(authed, monkeypatch):
    monkeypatch.setattr(settings, "MEMORY_DEMO_OWNERS", f"1:{USER_ID}")
    assert _outcomes(authed) == [200, 403, 404]


def test_guard_outcomes_supabase_mode_via_rest_adapter(supabase, authed, monkeypatch):
    seen = []

    def handler(request):
        if not request.url.path.endswith("/business_profiles"):
            return httpx.Response(200, json=[])  # E-11 also reads the snapshot (no list yet)
        seen.append(request.url.params["id"])
        return _rest_handler(request)

    client = SupabaseRestClient(URL, SecretStr("dummy"), transport=httpx.MockTransport(handler))
    monkeypatch.setattr(deps, "get_supabase_client", lambda: client)
    assert _outcomes(authed) == [200, 403, 404]
    assert seen == ["eq.1", "eq.2", "eq.99"]  # the REST ownership adapter served the guard


def test_anthropic_backend_selects_anthropic_provider(monkeypatch):
    from app.infra.anthropic_ai import AnthropicAIProvider

    deps._anthropic_provider.cache_clear()
    monkeypatch.setattr(settings, "AI_BACKEND", "anthropic")
    monkeypatch.setattr(settings, "LLM_API_KEY", SecretStr("dummy-key"))
    p = deps.get_ai_provider()
    assert type(p) is AnthropicAIProvider and deps.get_ai_provider() is p
    settings.ensure_backends_implemented()
    deps._anthropic_provider.cache_clear()


def test_fake_backend_selects_fake_provider():
    from app.infra.fake_ai import FakeAIProvider

    assert type(deps.get_ai_provider()) is FakeAIProvider


def test_anthropic_without_key_still_fails_fast(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    with pytest.raises(ValidationError, match="LLM_API_KEY"):
        Settings(_env_file=None, AI_BACKEND="anthropic")


def test_supabase_client_uses_rest_v1_base(supabase, monkeypatch):
    # SUPABASE_URL is the bare project URL (auth derives /auth/v1 from it); REST needs /rest/v1.
    paths = []

    def handle(self, request):
        paths.append(request.url.path)
        return httpx.Response(200, json=[], request=request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    for url in ("https://x.test", "https://x.test/"):
        deps._client_for.cache_clear()
        monkeypatch.setattr(settings, "SUPABASE_URL", url)
        SupabaseBusinessOwnership(deps.get_supabase_client()).get_business_access(101)
    assert paths == ["/rest/v1/business_profiles"] * 2


def test_ai_gateway_limiter_follows_backend(supabase, monkeypatch):
    from app.infra.supabase.ai_usage_limiter import SupabaseDailyCallLimiter

    deps._memory_ai_gateway.cache_clear()
    assert type(deps.get_ai_gateway()._limiter) is SupabaseDailyCallLimiter
    monkeypatch.setattr(settings, "REPO_BACKEND", "memory")
    gw = deps.get_ai_gateway()
    assert gw is deps.get_ai_gateway() and type(gw._limiter).__name__ == "DailyCallLimiter"
    deps._memory_ai_gateway.cache_clear()
