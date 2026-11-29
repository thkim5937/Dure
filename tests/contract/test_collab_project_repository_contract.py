"""Contract tests: every CollabProjectRepository implementation must pass these."""

import json
from dataclasses import dataclass

import httpx
import pytest
from pydantic import SecretStr

from app.infra.memory.project_repository import InMemoryCollabProjectRepository
from app.infra.supabase.project_repository import SupabaseCollabProjectRepository
from app.infra.supabase_rest import SupabaseRestClient


class FakePostgrest:
    """collab_projects: eq / in filters, PATCH returning changed rows."""

    def __init__(self):
        self.rows: list[dict] = []
        self.calls: list[httpx.Request] = []

    def transport(self):
        return httpx.MockTransport(self.handle)

    def handle(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(req)
        params = dict(req.url.params)
        rows = self.rows
        for key, val in params.items():
            if key in ("order", "limit"):
                continue
            op, _, arg = val.partition(".")
            assert op in ("eq", "in"), val
            allowed = [arg] if op == "eq" else arg.strip("()").split(",")
            rows = [r for r in rows if str(r[key]) in allowed]
        if req.method == "PATCH":
            for r in rows:
                r.update(json.loads(req.content))
            return httpx.Response(200, json=rows)
        return httpx.Response(200, json=rows[: int(params.get("limit", 10**9))])


@dataclass
class Env:
    repo: object
    seed: object


def memory_env(fake=None):
    repo = InMemoryCollabProjectRepository()
    return Env(repo, repo.seed)


def rest_env(fake=None):
    fake = fake or FakePostgrest()
    client = SupabaseRestClient("https://x.test/rest/v1", SecretStr("dummy"), transport=fake.transport())

    def seed(request_id, stage="planning"):
        fake.rows.append({"id": len(fake.rows) + 1, "request_id": request_id, "status": "in_progress", "stage": stage})

    return Env(SupabaseCollabProjectRepository(client), seed)


@pytest.fixture(params=[memory_env, rest_env], ids=lambda f: f.__name__)
def env(request):
    return request.param()


def test_planning_advances_to_idea_ready(env):
    env.seed(1, "planning")
    assert env.repo.advance_stage(1, "idea_ready").stage == "idea_ready"
    assert env.repo.get_by_request(1).stage == "idea_ready"


def test_same_stage_stays(env):
    env.seed(1, "idea_ready")
    assert env.repo.advance_stage(1, "idea_ready").stage == "idea_ready"


def test_never_lowers(env):
    env.seed(1, "content_ready")
    p = env.repo.advance_stage(1, "idea_ready")
    assert p.stage == "content_ready" and env.repo.get_by_request(1).stage == "content_ready"
    env.seed(2, "running")
    assert env.repo.advance_stage(2, "content_ready").stage == "running"


def test_idea_ready_to_content_ready(env):
    env.seed(1, "idea_ready")
    assert env.repo.advance_stage(1, "content_ready").stage == "content_ready"


def test_unknown_request_returns_none(env):
    assert env.repo.get_by_request(9) is None
    assert env.repo.advance_stage(9, "idea_ready") is None


@pytest.mark.parametrize("target", ["planning", "running", "completed", "bogus"])
def test_invalid_target_raises(env, target):
    env.seed(1, "planning")
    with pytest.raises(ValueError):
        env.repo.advance_stage(1, target)


def test_other_requests_untouched(env):
    env.seed(1, "planning")
    env.seed(2, "planning")
    env.repo.advance_stage(1, "idea_ready")
    assert env.repo.get_by_request(2).stage == "planning"


def test_rest_advance_is_one_conditional_patch():
    fake = FakePostgrest()
    env = rest_env(fake)
    env.seed(1, "planning")
    env.repo.advance_stage(1, "content_ready")
    (call,) = fake.calls
    assert call.method == "PATCH"
    assert dict(call.url.params) == {"request_id": "eq.1", "stage": "in.(planning,idea_ready)"}
    assert json.loads(call.content) == {"stage": "content_ready"}
    assert call.headers["Prefer"] == "return=representation"


def test_rest_already_higher_falls_back_to_get():
    fake = FakePostgrest()
    env = rest_env(fake)
    env.seed(1, "running")
    env.repo.advance_stage(1, "idea_ready")
    assert [c.method for c in fake.calls] == ["PATCH", "GET"]
    assert dict(fake.calls[0].url.params)["stage"] == "in.(planning)"
