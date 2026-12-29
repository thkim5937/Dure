import httpx
from pydantic import SecretStr

from app.domain.recommendation_v12 import recommend, score
from app.infra.supabase.candidate_reader import PROFILE_COLUMNS, SupabaseCandidateReader


def prof(id, status="verified", **kw):
    row = {
        "id": id, "category": "cafe", "target_customers": ["student"], "mood_tags": ["calm"],
        "hot_times": ["mon_morning"], "district": "Mapo", "verification_status": status,
        "wanted_collaboration_types": [],
    }
    return row | kw


def reader(profiles, posts=(), requests=(), projects=(), photos=()):
    calls = []

    def handler(req):
        t = req.url.path.rsplit("/", 1)[-1]
        calls.append((t, dict(req.url.params)))
        q = req.url.params
        if t == "business_profiles":
            rows = list(profiles)
            if "id" in q and q["id"].startswith("eq."):
                rows = [r for r in rows if r["id"] == int(q["id"][3:])]
            else:
                rows = [r for r in rows if q.get("verification_status") == "eq." + r["verification_status"]
                        and r["id"] != int(q["id"][4:])]
            return httpx.Response(200, json=[{k: r[k] for k in q["select"].split(",")} for r in rows])
        data = {"collab_posts": posts, "collab_requests": requests,
                "collab_projects": projects, "business_photos": photos}[t]
        return httpx.Response(200, json=list(data))

    from app.infra.supabase_rest import SupabaseRestClient

    client = SupabaseRestClient("https://x.test/rest/v1", SecretStr("dummy"), transport=httpx.MockTransport(handler))
    return SupabaseCandidateReader(client), calls


def test_only_verified_and_not_searcher():
    r, calls = reader([prof(1), prof(2), prof(3, "pending"), prof(4, "rejected")])
    cands, _ = r.load_candidates(1)
    assert [c.id for c in cands] == [2]
    tables = [t for t, _ in calls]
    assert len(tables) == len(set(tables))


def test_history_pending_and_accepted_in_progress():
    reqs = [
        {"id": 10, "sender_business_id": 1, "receiver_business_id": 2, "status": "pending"},
        {"id": 11, "sender_business_id": 3, "receiver_business_id": 1, "status": "accepted"},
        {"id": 12, "sender_business_id": 1, "receiver_business_id": 3, "status": "rejected"},
    ]
    projs = [{"request_id": 11, "status": "in_progress"}]
    r, _ = reader([prof(1), prof(2), prof(3), prof(4)], requests=reqs, projects=projs)
    _, hist = r.load_candidates(1)
    assert hist[2].request_statuses == ("pending",) and hist[2].project_status is None
    assert hist[3].request_statuses == ("accepted", "rejected")
    assert hist[3].project_status == "in_progress"
    assert 4 not in hist


def test_open_post_collab_types_photo_mood():
    r, _ = reader(
        [prof(1), prof(2), prof(3)],
        posts=[{"business_id": 2}], photos=[{"business_id": 2}, {"business_id": 3}],
    )
    cands, _ = r.load_candidates(1)
    by = {c.id: c for c in cands}
    assert by[2].open_post and not by[3].open_post
    assert all(c.collab_types == frozenset() and c.photo_mood is None for c in cands)


def test_null_arrays_and_district():
    nulls = {"target_customers": None, "mood_tags": None, "hot_times": None, "district": None}
    r, _ = reader([prof(1, **nulls), prof(2, **nulls)])
    p = r.load_profile(1)
    assert p.target_customers == p.mood_tags == p.hot_times == frozenset()
    assert p.district == ""
    assert r.load_profile(99) is None


def test_load_profile_ignores_status_and_columns_are_minimal():
    r, calls = reader([prof(1, "pending")])
    assert r.load_profile(1).id == 1
    cols = set(PROFILE_COLUMNS.split(","))
    assert cols == {"id", "category", "target_customers", "mood_tags", "hot_times", "district",
                    "wanted_collaboration_types"}
    assert not {"business_number", "address", "owner_id"} & cols
    assert calls[0][1]["select"] == PROFILE_COLUMNS
    assert "verification_status" not in calls[0][1]


def test_end_to_end_in_progress_pair_excluded():
    reqs = [{"id": 11, "sender_business_id": 3, "receiver_business_id": 1, "status": "accepted"}]
    projs = [{"request_id": 11, "status": "in_progress"}]
    r, _ = reader([prof(1), prof(2), prof(3)], requests=reqs, projects=projs)
    cands, hist = r.load_candidates(1)
    res = recommend(r.load_profile(1), cands, hist)
    assert [i.business_id for i in res.items] == [2]


def test_wanted_collaboration_types_reach_profiles_and_dedupe():
    rows = [prof(1, wanted_collaboration_types=["pop_up", "pop_up", "joint_event"]),
            prof(2, wanted_collaboration_types=["joint_product"])]
    r, _ = reader(rows)
    assert r.load_profile(1).collab_types == frozenset({"pop_up", "joint_event"})
    cands, _ = r.load_candidates(1)
    assert cands[0].collab_types == frozenset({"joint_product"})


def test_null_and_empty_wanted_collaboration_types_are_empty():
    r, _ = reader([prof(1, wanted_collaboration_types=None), prof(2, wanted_collaboration_types=[])])
    assert r.load_profile(1).collab_types == frozenset()
    cands, _ = r.load_candidates(1)
    assert cands[0].collab_types == frozenset()


def test_s_collab_from_loaded_profiles():
    rows = [prof(1, wanted_collaboration_types=["joint_product", "pop_up"]),
            prof(2, wanted_collaboration_types=["pop_up", "joint_event"]),
            prof(3, wanted_collaboration_types=[])]
    r, _ = reader(rows)
    a = r.load_profile(1)
    cands, _ = r.load_candidates(1)
    by = {c.id: c for c in cands}
    assert score(a, by[2]).s_collab == 1 / 3
    assert score(a, by[3]).s_collab == 0.5


def test_load_cards_orders_photos_by_display_order_then_id():
    calls = []

    def handler(req):
        t = req.url.path.rsplit("/", 1)[-1]
        calls.append((t, dict(req.url.params)))
        if t == "business_profiles":
            return httpx.Response(200, json=[{"id": 1, "business_name": "n"}])
        return httpx.Response(200, json=[{"business_id": 1, "image_url": "u"}])

    from app.infra.supabase_rest import SupabaseRestClient

    client = SupabaseRestClient("https://x.test/rest/v1", SecretStr("dummy"), transport=httpx.MockTransport(handler))
    cards = SupabaseCandidateReader(client).load_cards([1])
    assert cards[1].photo_url == "u"
    assert [p["order"] for t, p in calls if t == "business_photos"] == ["display_order,id"]
