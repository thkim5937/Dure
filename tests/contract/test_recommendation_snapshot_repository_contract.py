"""Contract tests: every RecommendationSnapshotRepository implementation must pass these."""

import json
import re
import uuid
from decimal import Decimal

import httpx
import pytest
from pydantic import SecretStr

from app.domain.recommendation_v12 import ItemInternals, RecommendationItem, ScoreResult
from app.infra.memory.recommendation_snapshot_repository import (
    InMemoryRecommendationSnapshotRepository,
)
from app.infra.supabase.recommendation_snapshot_repository import (
    MODEL_VERSION,
    SupabaseRecommendationSnapshotRepository,
)
from app.infra.supabase_rest import SupabaseRestClient


class FakePostgrest:
    """Behaves like PostgREST for collab_matches: bulk POST, eq filters, ->> filter, order, limit."""

    def __init__(self):
        self.rows: list[dict] = []
        self.calls: list[httpx.Request] = []
        self._next = 1

    def transport(self):
        return httpx.MockTransport(self.handle)

    def handle(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(req)
        if req.method == "POST":
            body = json.loads(req.content)
            assert isinstance(body, list)
            out = []
            for b in body:
                row = {"id": self._next, "created_at": f"2026-01-01T00:00:{self._next:02d}+00:00"} | b
                self._next += 1
                self.rows.append(row)
                out.append(row)
            return httpx.Response(201, json=out)
        params = dict(req.url.params)
        rows = list(self.rows)
        for key, val in params.items():
            if key in ("select", "order", "limit"):
                continue
            want = val.removeprefix("eq.")
            if key == "match_reason->>list_id":
                rows = [r for r in rows if r["match_reason"]["list_id"] == want]
            else:
                rows = [r for r in rows if str(r[key]) == want]
        if params.get("order") == "created_at.desc,id.desc":
            rows.sort(key=lambda r: (r["created_at"], r["id"]), reverse=True)
        if "limit" in params:
            rows = rows[: int(params["limit"])]
        cols = params["select"].split(",")
        return httpx.Response(200, json=[{c: r[c] for c in cols} for r in rows])


def rest_repo(fake=None):
    fake = fake or FakePostgrest()
    client = SupabaseRestClient("https://x.test/rest/v1", SecretStr("dummy"), transport=fake.transport())
    return SupabaseRecommendationSnapshotRepository(client)


FACTORIES = [InMemoryRecommendationSnapshotRepository, rest_repo]


@pytest.fixture(params=FACTORIES, ids=lambda f: getattr(f, "__name__", str(f)))
def repo(request):
    return request.param()


def item(business_id, score=0.7312, past=False):
    zero = ScoreResult(0, 0, 0, 0, 0, 0, 0, score, score)
    return RecommendationItem(
        business_id, ("slow_time_overlap", "complementary_customers"), past, ItemInternals(score, zero, False)
    )


ITEMS = [item(10, 0.9), item(11, 0.8123, True), item(12, 0.5)]


def test_latest_none_before_save(repo):
    assert repo.latest(1) is None


def test_save_then_latest_same_list_in_rank_order(repo):
    saved = repo.save(1, ITEMS, MODEL_VERSION)
    got = repo.latest(1)
    assert got.list_id == saved.list_id == str(uuid.UUID(saved.list_id))
    assert [e.rank for e in got.entries] == [1, 2, 3]
    assert [e.business_id for e in got.entries] == [10, 11, 12]
    assert len({e.match_id for e in got.entries}) == 3
    assert all(isinstance(e.match_id, int) for e in got.entries)
    assert [e.match_id for e in got.entries] == [e.match_id for e in saved.entries]
    assert got.entries[1].past_collaboration is True
    assert got.entries[0].reason_codes == ("slow_time_overlap", "complementary_customers")


def test_second_save_replaces_latest(repo):
    first = repo.save(1, ITEMS, MODEL_VERSION)
    second = repo.save(1, ITEMS[:2], MODEL_VERSION)
    got = repo.latest(1)
    assert got.list_id == second.list_id != first.list_id
    assert len(got.entries) == 2


def test_searchers_do_not_mix(repo):
    a = repo.save(1, ITEMS, MODEL_VERSION)
    b = repo.save(2, [item(20)], MODEL_VERSION)
    assert repo.latest(1).list_id == a.list_id
    assert [e.business_id for e in repo.latest(2).entries] == [20]
    assert repo.latest(2).list_id == b.list_id


def test_scores_round_trip_as_four_places(repo):
    repo.save(1, ITEMS, MODEL_VERSION)
    scores = [e.score for e in repo.latest(1).entries]
    assert scores == [Decimal("0.9000"), Decimal("0.8123"), Decimal("0.5000")]
    assert all(s.as_tuple().exponent == -4 for s in scores)


def test_save_empty_raises(repo):
    with pytest.raises(ValueError):
        repo.save(1, [], MODEL_VERSION)


def test_rest_one_bulk_post_without_id_and_prefer_header():
    fake = FakePostgrest()
    rest_repo(fake).save(1, ITEMS, MODEL_VERSION)
    assert [c.method for c in fake.calls] == ["POST"]
    body = json.loads(fake.calls[0].content)
    assert len(body) == 3 and all("id" not in r for r in body)
    assert body[0] == {
        "business_a_id": 1,
        "business_b_id": 10,
        "match_score": 0.9,
        "model_version": "v1.2",
        "match_reason": {
            "list_id": fake.rows[0]["match_reason"]["list_id"],
            "rank": 1,
            "score": "0.9000",
            "reason_codes": ["slow_time_overlap", "complementary_customers"],
            "past_collaboration": False,
        },
    }
    assert fake.calls[0].headers["Prefer"] == "return=representation"


def test_rest_latest_queries():
    fake = FakePostgrest()
    r = rest_repo(fake)
    s = r.save(1, ITEMS, MODEL_VERSION)
    fake.calls.clear()
    r.latest(1)
    first, second = (dict(c.url.params) for c in fake.calls)
    assert first == {"select": "match_reason", "business_a_id": "eq.1", "order": "created_at.desc,id.desc", "limit": "1"}
    assert second["match_reason->>list_id"] == f"eq.{s.list_id}"
    assert re.fullmatch(r"id,business_b_id,match_score,match_reason,created_at", second["select"])


def test_rest_orders_by_rank_not_id():
    fake = FakePostgrest()
    r = rest_repo(fake)
    r.save(1, ITEMS, MODEL_VERSION)
    fake.rows.reverse()  # DB returns rows in reverse id order
    assert [e.rank for e in r.latest(1).entries] == [1, 2, 3]
