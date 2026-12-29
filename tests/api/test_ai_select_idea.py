"""M6-05: E-21 selection advances the project stage to idea_ready and never lowers it."""
# ruff: noqa: F811 (the env fixture is reused from test_ai_ideas)

from pydantic import SecretStr

from app.api import deps
from app.domain.repositories import NewIdea
from app.infra.memory.project_repository import InMemoryCollabProjectRepository
from app.infra.supabase.content_repository import SupabaseCollabContentRepository
from app.infra.supabase.project_repository import SupabaseCollabProjectRepository
from app.infra.supabase_rest import SupabaseRestClient
from app.main import app
from tests.api.test_ai_ideas import HDR, STRANGER, Auth, env, err, post  # noqa: F401
from tests.contract.test_collab_content_repository_contract import FakePostgrest

SELECT = "/v1/collab-requests/{}/ideas/{}/select"


def select(env, rid, idea_id):
    return env.client.post(SELECT.format(rid, idea_id), headers=HDR)


def make_ideas(env, rid=None):
    post(env, rid or env.accepted)
    return [i.id for i in env.contents.list_ideas(rid or env.accepted)]


def stage(env):
    return env.projects.get_by_request(env.accepted).stage


def test_memory_stage_becomes_idea_ready(env):
    a, *_ = make_ideas(env)
    assert stage(env) == "planning"
    res = select(env, env.accepted, a)
    assert res.status_code == 200
    assert res.json()["data"] == {"idea_id": a, "is_selected": True, "stage": "idea_ready"}
    assert stage(env) == "idea_ready"


def test_reselect_leaves_only_latest_selected(env):
    a, b, _ = make_ideas(env)
    select(env, env.accepted, a)
    select(env, env.accepted, b)
    assert [i.id for i in env.contents.list_ideas(env.accepted) if i.is_selected] == [b]


def test_idea_of_other_request_404_no_stage_change(env):
    other_idea = env.contents.add_ideas(env.pending, [NewIdea("x", "y")], None)[0].id
    make_ideas(env)
    err(select(env, env.accepted, other_idea), 404, "NOT_FOUND")
    assert stage(env) == "planning"


def test_non_participant_403(env):
    a, *_ = make_ideas(env)
    app.dependency_overrides[deps.get_authenticator] = lambda: Auth(STRANGER)
    err(select(env, env.accepted, a), 403, "AUTH_FORBIDDEN")
    assert stage(env) == "planning"


def test_content_ready_never_lowered(env):
    a, *_ = make_ideas(env)
    env.projects.advance_stage(env.accepted, "content_ready")
    res = select(env, env.accepted, a)
    assert res.status_code == 200 and res.json()["data"]["stage"] == "idea_ready"
    assert stage(env) == "content_ready"


def test_project_missing_500(env):
    a, *_ = make_ideas(env)
    app.dependency_overrides[deps.get_collab_project_repository] = lambda: InMemoryCollabProjectRepository()
    err(select(env, env.accepted, a), 500, "INTERNAL_ERROR")


def test_supabase_mode_select_then_conditional_stage_patch(env):
    def client(fake):
        return SupabaseRestClient("https://x.test/rest/v1", SecretStr("dummy"), transport=fake.transport())

    content_fake, project_fake = FakePostgrest(), FakePostgrest()
    project_fake.rows.append({"id": 1, "request_id": env.accepted, "status": "in_progress", "stage": "planning"})
    contents = SupabaseCollabContentRepository(client(content_fake))
    projects = SupabaseCollabProjectRepository(client(project_fake))
    app.dependency_overrides[deps.get_collab_content_repository] = lambda: contents
    app.dependency_overrides[deps.get_collab_project_repository] = lambda: projects
    assert post(env, env.accepted).status_code == 201  # E-19 only reads the project (get_by_request)
    project_fake.calls.clear()
    a = content_fake.rows[0]["id"]
    content_fake.calls.clear()

    res = select(env, env.accepted, a)
    assert res.status_code == 200 and res.json()["data"]["stage"] == "idea_ready"
    assert [c.method for c in content_fake.calls] == ["POST"]
    assert content_fake.calls[0].url.path.endswith("/rpc/nook_select_collab_idea")
    assert [c.method for c in project_fake.calls] == ["GET", "PATCH"]
    patch = project_fake.calls[1]
    assert patch.url.path.endswith("/collab_projects")
    assert patch.url.params["stage"] == "in.(planning)"
    assert patch.url.params["request_id"] == f"eq.{env.accepted}"
    assert project_fake.rows[0]["stage"] == "idea_ready"
