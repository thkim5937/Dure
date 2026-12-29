"""Contract tests: every CollabContentRepository implementation must pass these."""

import json

import httpx
import pytest
from pydantic import SecretStr

from app.core.errors import AppError, ErrorCode
from app.domain.repositories import NewIdea, NewPost
from app.infra.memory.content_repository import InMemoryCollabContentRepository
from app.infra.supabase.content_repository import SupabaseCollabContentRepository
from app.infra.supabase_rest import SupabaseRestClient


class FakePostgrest:
    """collab_contents: bulk POST, PATCH returning changed rows, eq / in / is.true filters, order, limit."""

    def __init__(self):
        self.rows: list[dict] = []
        self.calls: list[httpx.Request] = []
        self._next = 1

    def transport(self):
        return httpx.MockTransport(self.handle)

    def _match(self, row, params):
        for key, val in params.items():
            if key in ("select", "order", "limit"):
                continue
            op, _, arg = val.partition(".")
            if op == "eq":
                ok = str(row[key]) == arg
            elif op == "in":
                ok = str(row[key]) in arg.strip("()").split(",")
            elif op == "is":
                ok = row[key] is (arg == "true")
            else:
                raise AssertionError(f"unsupported filter {key}={val}")
            if not ok:
                return False
        return True

    def _select_idea(self, args):
        rid, iid = args["p_request_id"], args["p_idea_id"]
        ideas = [r for r in self.rows if r["collab_request_id"] == rid and r["content_type"] == "collab_idea"]
        target = next((r for r in ideas if r["id"] == iid), None)
        if target is None:
            return httpx.Response(200, json={"result": "not_found"})
        for r in ideas:
            r["is_selected"] = r is target
        keys = ("id", "collab_request_id", "title", "idea_text", "is_selected")
        return httpx.Response(200, json={"result": "ok"} | {k: target[k] for k in keys})

    def handle(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(req)
        if req.method == "POST" and req.url.path.endswith("/rpc/nook_select_collab_idea"):
            return self._select_idea(json.loads(req.content))
        if req.method == "POST":
            out = []
            for b in json.loads(req.content):
                assert "id" not in b
                row = {
                    "id": self._next,
                    "created_at": f"2026-01-01T00:00:{self._next:02d}+00:00",
                    "is_selected": False,
                    "hashtags": [],
                    "asset_format": None,
                    "idea_text": None,
                    "marketing_copy": None,
                } | b
                self._next += 1
                self.rows.append(row)
                out.append(row)
            return httpx.Response(201, json=out)
        params = dict(req.url.params)
        rows = [r for r in self.rows if self._match(r, params)]
        if req.method == "PATCH":
            for r in rows:
                r.update(json.loads(req.content))
            return httpx.Response(200, json=rows)
        if params.get("order") == "created_at.asc,id.asc":
            rows.sort(key=lambda r: (r["created_at"], r["id"]))
        if "limit" in params:
            rows = rows[: int(params["limit"])]
        return httpx.Response(200, json=rows)


def rest_repo(fake=None):
    fake = fake or FakePostgrest()
    client = SupabaseRestClient("https://x.test/rest/v1", SecretStr("dummy"), transport=fake.transport())
    return SupabaseCollabContentRepository(client)


@pytest.fixture(params=[InMemoryCollabContentRepository, rest_repo], ids=lambda f: f.__name__)
def repo(request):
    return request.param()


def ideas(*names):
    return [NewIdea(n, f"text {n}") for n in names]


def test_add_three_then_list_in_order(repo):
    added = repo.add_ideas(1, ideas("a", "b", "c"), {"model": "x"})
    got = repo.list_ideas(1)
    assert [i.title for i in got] == ["a", "b", "c"]
    assert got == added
    assert got[0].idea_text == "text a" and all(not i.is_selected for i in got)
    assert len({i.id for i in got}) == 3 and all(isinstance(i.id, int) for i in got)


def test_second_add_keeps_first(repo):
    repo.add_ideas(1, ideas("a", "b", "c"), None)
    repo.add_ideas(1, ideas("d"), None)
    assert [i.title for i in repo.list_ideas(1)] == ["a", "b", "c", "d"]


def test_select_then_selected_idea(repo):
    _, b, _ = repo.add_ideas(1, ideas("a", "b", "c"), None)
    assert repo.selected_idea(1) is None
    assert repo.select_idea(1, b.id).id == b.id
    assert repo.selected_idea(1).id == b.id
    assert repo.selected_idea(1).is_selected


def test_selecting_another_leaves_exactly_one(repo):
    a, b, _ = repo.add_ideas(1, ideas("a", "b", "c"), None)
    repo.select_idea(1, a.id)
    repo.select_idea(1, b.id)
    assert [i.id for i in repo.list_ideas(1) if i.is_selected] == [b.id]
    assert repo.selected_idea(1).id == b.id


def test_foreign_idea_returns_none_and_keeps_selection(repo):
    a, *_ = repo.add_ideas(1, ideas("a", "b"), None)
    (other,) = repo.add_ideas(2, ideas("x"), None)
    repo.select_idea(1, a.id)
    assert repo.select_idea(1, other.id) is None
    assert repo.select_idea(1, 9999) is None
    assert repo.selected_idea(1).id == a.id
    assert repo.selected_idea(2) is None


def test_posts_are_not_ideas(repo):
    repo.add_post(1, NewPost("t", "copy", ("#a",)), None)
    assert repo.list_ideas(1) == []
    assert repo.selected_idea(1) is None


def test_add_post_round_trips(repo):
    post = repo.add_post(1, NewPost("title", "copy text", ("#a", "#b")), {"model": "x"})
    assert (post.request_id, post.title, post.marketing_copy, post.hashtags) == (1, "title", "copy text", ("#a", "#b"))
    assert isinstance(post.id, int)


def test_rest_ideas_posted_in_bulk_without_id():
    fake = FakePostgrest()
    rest_repo(fake).add_ideas(1, ideas("a", "b", "c"), {"model": "x"})
    assert [c.method for c in fake.calls] == ["POST"]
    body = json.loads(fake.calls[0].content)
    assert len(body) == 3
    assert all("id" not in r and r["content_type"] == "collab_idea" and r["creation_mode"] == "ai" for r in body)
    assert all(r["collab_request_id"] == 1 and r["ai_metadata"] == {"model": "x"} for r in body)
    assert fake.calls[0].headers["Prefer"] == "return=representation"


def test_rest_post_body():
    fake = FakePostgrest()
    rest_repo(fake).add_post(1, NewPost("t", "c", ("#a",)), None)
    body = json.loads(fake.calls[0].content)
    assert isinstance(body, list) and "id" not in body[0]
    assert body[0]["content_type"] == "instagram"
    assert (body[0]["asset_format"], body[0]["creation_mode"], body[0]["hashtags"]) == ("post", "ai", ["#a"])


def test_rest_select_sends_single_rpc():
    fake = FakePostgrest()
    r = rest_repo(fake)
    a, b = r.add_ideas(1, ideas("a", "b"), None)
    r.select_idea(1, a.id)
    fake.calls.clear()
    assert r.select_idea(1, b.id).id == b.id
    (call,) = fake.calls
    assert call.method == "POST" and call.url.path.endswith("/rpc/nook_select_collab_idea")
    assert json.loads(call.content) == {"p_request_id": 1, "p_idea_id": b.id}


def test_rest_foreign_idea_returns_none_after_single_rpc():
    fake = FakePostgrest()
    r = rest_repo(fake)
    r.add_ideas(1, ideas("a"), None)
    (other,) = r.add_ideas(2, ideas("x"), None)
    before = [dict(row) for row in fake.rows]
    fake.calls.clear()
    assert r.select_idea(1, other.id) is None
    assert [c.url.path.rsplit("/", 1)[-1] for c in fake.calls] == ["nook_select_collab_idea"]
    assert fake.rows == before


@pytest.mark.parametrize(
    "payload",
    [[], None, {}, {"result": "weird"}, {"result": "ok", "id": 1}],
)
def test_rest_unexpected_rpc_result_is_internal_error(payload):
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=payload))
    client = SupabaseRestClient("https://x.test/rest/v1", SecretStr("dummy"), transport=transport)
    with pytest.raises(AppError) as exc:
        SupabaseCollabContentRepository(client).select_idea(1, 1)
    assert exc.value.code == ErrorCode.INTERNAL_ERROR
