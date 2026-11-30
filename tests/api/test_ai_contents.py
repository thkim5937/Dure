"""M6-06: E-22 goes through the AI gateway, stores the post in CollabContentRepository and advances the stage."""
# ruff: noqa: F811 (the env fixture is reused from test_ai_ideas)

import time

from pydantic import SecretStr

from app.api import deps
from app.domain.ai import ContentDraft, ProviderTimeout, ShopSummary
from app.domain.ai_gateway import AIGateway, DailyCallLimiter
from app.domain.collab_request_service import utc_now
from app.domain.repositories import NewIdea
from app.infra.supabase.content_repository import SupabaseCollabContentRepository
from app.infra.supabase.project_repository import SupabaseCollabProjectRepository
from app.infra.supabase_rest import SupabaseRestClient
from app.main import app
from tests.api.test_ai_ideas import (  # noqa: F401
    HDR,
    RECEIVER_NAME,
    SENDER_NAME,
    STRANGER,
    Auth,
    env,
    err,
)
from tests.contract.test_collab_content_repository_contract import FakePostgrest

URL = "/v1/collab-requests/{}/contents"
DRAFT = ContentDraft("T", "B", ("#a", "#b"))


class ContentStub:
    def __init__(self, result=DRAFT, raises=None):
        self.result, self.raises, self.calls = result, raises, []

    def generate_content(self, idea, sender, receiver, format, *, timeout_s=7.0):
        self.calls.append((idea, sender, receiver, format))
        if self.raises:
            raise self.raises
        return self.result


def use_stub(env, **kw):
    env.provider = ContentStub(**kw)
    app.dependency_overrides[deps.get_ai_provider] = lambda: env.provider


def select_one(env):
    idea = env.contents.add_ideas(env.accepted, [NewIdea("idea-title", "idea-desc")], None)[0]
    env.contents.select_idea(env.accepted, idea.id)


def post(env, fmt="post", rid=None):
    return env.client.post(URL.format(rid or env.accepted), headers=HDR, json={"format": fmt})


def stage(env):
    return env.projects.get_by_request(env.accepted).stage


def test_ok_saved_and_stage_content_ready(env):
    use_stub(env)
    select_one(env)
    res = post(env)
    assert res.status_code == 201, res.text
    data = res.json()["data"]
    assert data["ai_generated"] is True and data["disclosure"]
    assert (data["format"], data["title"], data["body"], data["hashtags"]) == ("post", "T", "B", ["#a", "#b"])
    saved = env.contents._posts
    assert [(p.id, p.request_id, p.title, p.marketing_copy, p.hashtags) for p in saved] == [
        (data["content_id"], env.accepted, "T", "B", ("#a", "#b"))
    ]
    assert stage(env) == "content_ready"


def test_no_selected_idea_409_nothing_saved(env):
    use_stub(env)
    err(post(env), 409, "REQUEST_INVALID_STATE")
    assert env.contents._posts == [] and env.provider.calls == [] and stage(env) == "planning"


def test_consent_missing_403(env):
    use_stub(env)
    select_one(env)
    app.dependency_overrides[deps.get_authenticator] = lambda: Auth(meta={})
    err(post(env), 403, "CONSENT_REQUIRED")
    assert env.contents._posts == [] and stage(env) == "planning"


def test_non_participant_403(env):
    use_stub(env)
    select_one(env)
    app.dependency_overrides[deps.get_authenticator] = lambda: Auth(STRANGER)
    err(post(env), 403, "AUTH_FORBIDDEN")
    assert env.contents._posts == [] and stage(env) == "planning"


def test_limit_429(env):
    use_stub(env)
    select_one(env)
    app.dependency_overrides[deps.get_ai_gateway] = lambda: AIGateway(DailyCallLimiter(0, utc_now), time.monotonic)
    err(post(env), 429, "AI_LIMIT_EXCEEDED")
    assert env.provider.calls == [] and env.contents._posts == [] and stage(env) == "planning"


def test_provider_timeout_twice_504(env):
    use_stub(env, raises=ProviderTimeout())
    select_one(env)
    err(post(env), 504, "AI_TIMEOUT")
    assert len(env.provider.calls) == 2 and env.contents._posts == [] and stage(env) == "planning"


def test_invalid_output_500_no_stage_change(env):
    use_stub(env, result=ContentDraft(" ", "B", ()))
    select_one(env)
    err(post(env), 500, "INTERNAL_ERROR")
    assert env.contents._posts == [] and stage(env) == "planning"


def test_provider_gets_summaries_and_no_business_name(env):
    use_stub(env)
    select_one(env)
    post(env, "story")
    (idea, sender, receiver, fmt), *_ = env.provider.calls
    assert isinstance(sender, ShopSummary) and isinstance(receiver, ShopSummary) and fmt == "story"
    seen = repr((idea, sender, receiver))
    assert SENDER_NAME not in seen and RECEIVER_NAME not in seen


def test_supabase_mode_caption_saved_as_copy_then_conditional_stage_patch(env):
    use_stub(env)

    def client(fake):
        return SupabaseRestClient("https://x.test/rest/v1", SecretStr("dummy"), transport=fake.transport())

    content_fake, project_fake = FakePostgrest(), FakePostgrest()
    project_fake.rows.append({"id": 1, "request_id": env.accepted, "status": "in_progress", "stage": "idea_ready"})
    contents = SupabaseCollabContentRepository(client(content_fake))
    projects = SupabaseCollabProjectRepository(client(project_fake))
    app.dependency_overrides[deps.get_collab_content_repository] = lambda: contents
    app.dependency_overrides[deps.get_collab_project_repository] = lambda: projects
    idea = contents.add_ideas(env.accepted, [NewIdea("t", "d")], None)[0]
    contents.select_idea(env.accepted, idea.id)
    content_fake.calls.clear()
    project_fake.calls.clear()

    res = post(env, "caption")
    assert res.status_code == 201, res.text
    inserts = [c for c in content_fake.calls if c.method == "POST"]
    assert len(inserts) == 1 and inserts[0].url.path.endswith("/collab_contents")
    row = content_fake.rows[-1]
    assert (row["content_type"], row["asset_format"], row["creation_mode"]) == ("instagram", "copy", "ai")
    assert [c.method for c in project_fake.calls] == ["GET", "PATCH"]
    patch = project_fake.calls[1]
    assert patch.url.path.endswith("/collab_projects")
    assert patch.url.params["stage"] == "in.(planning,idea_ready)"
    assert project_fake.rows[0]["stage"] == "content_ready"


def test_supabase_mode_no_selected_idea_409(env):
    use_stub(env)
    content_fake, project_fake = FakePostgrest(), FakePostgrest()
    project_fake.rows.append({"id": 1, "request_id": env.accepted, "status": "in_progress", "stage": "planning"})

    def client(fake):
        return SupabaseRestClient("https://x.test/rest/v1", SecretStr("dummy"), transport=fake.transport())

    app.dependency_overrides[deps.get_collab_content_repository] = lambda: SupabaseCollabContentRepository(
        client(content_fake)
    )
    app.dependency_overrides[deps.get_collab_project_repository] = lambda: SupabaseCollabProjectRepository(
        client(project_fake)
    )

    err(post(env), 409, "REQUEST_INVALID_STATE")
    assert [c for c in content_fake.calls if c.method == "POST"] == []
    assert [c for c in project_fake.calls if c.method == "PATCH"] == []
    assert env.provider.calls == [] and project_fake.rows[0]["stage"] == "planning"
