"""Recommendation v1.2 list builder: eligibility, exclusion, tiers, ordering, top-3, reasons.

The answer-sheet fixture (D-88) is loaded read-only and never edited to match code.
"""

import dataclasses
from pathlib import Path

import pytest
import yaml

from app.domain import recommendation as public_entry
from app.domain.recommendation_v12 import (
    PairHistory,
    ShopProfile,
    rank_candidates,
    reason_codes,
    recommend,
    score,
)

SHEET = yaml.safe_load(
    (Path(__file__).parent / "fixtures" / "recommendation_v1_2_answer_sheet.yaml").read_text(
        encoding="utf-8"
    )
)
W, C = SHEET["worlds"], SHEET["components"]


def P(d: dict) -> ShopProfile:
    return ShopProfile(
        id=d["id"],
        category=d["category"],
        target_customers=frozenset(d.get("target_customers", [])),
        mood_tags=frozenset(d.get("mood_tags", [])),
        photo_mood=d.get("photo_mood"),
        hot_times=frozenset(d.get("hot_times", [])),
        district=d["district"],
        collab_types=frozenset(d.get("collab_types", [])),
        open_post=bool(d.get("open_post", False)),
    )


def H(d: dict) -> PairHistory:
    return PairHistory(tuple(r["status"] for r in d.get("requests", [])), d.get("project"))


V1_SEARCHER = P(W["V1"]["searcher"])
V1_RAW = {d["id"]: d for d in W["V1"]["candidates"]}
V1 = {i: P(d) for i, d in V1_RAW.items()}
V1_HIST = {i: H(d) for i, d in V1_RAW.items()}
SEED_SEARCHER = P(W["SEED_demo"]["searcher"])
SEED_RAW = {d["id"]: d for d in W["SEED_demo"]["candidates"]}
SEED = {i: P(d) for i, d in SEED_RAW.items()}
SEED_HIST = {i: H(d) for i, d in SEED_RAW.items()}


def ids(items):
    return [i.business_id for i in items]


def shop(id, **kw):
    base = {
        "category": "bakery",
        "target_customers": frozenset({"20s"}),
        "mood_tags": frozenset({"warm"}),
        "photo_mood": None,
        "hot_times": frozenset({"weekend_morning"}),
        "district": "d",
        "collab_types": frozenset(),
        "open_post": False,
    }
    return ShopProfile(id=id, **{**base, **kw})


# ---- mapped from the v0 tests (same intent where one exists) ----------------------------


def test_ranking_by_score_and_tie_by_id():  # v0 test_ranking_scores_and_tie_by_id
    s = shop(1, category="flower")
    strong = shop(2)
    weak = [shop(4, target_customers=frozenset({"x"})), shop(3, target_customers=frozenset({"x"}))]
    out = rank_candidates(s, [*weak, strong])
    assert ids(out) == [2, 3, 4]  # best score first; equal scores -> lower id first
    assert out[1].internal.score4 == out[2].internal.score4 < out[0].internal.score4


def test_input_order_does_not_matter():
    pool = list(V1.values())
    a = recommend(V1_SEARCHER, pool, V1_HIST)
    b = recommend(V1_SEARCHER, reversed(pool), V1_HIST)
    assert a == b


def test_list_is_cut_to_three():  # v0 test_limit
    out = recommend(V1_SEARCHER, V1.values(), V1_HIST)
    assert len(out.items) == 3
    assert len(rank_candidates(V1_SEARCHER, V1.values(), V1_HIST)) == 7


@pytest.mark.parametrize("limit", [0, -1])
def test_no_caller_supplied_limit(limit):  # v0 test_limit_below_one_raises: limit is now fixed
    with pytest.raises(TypeError):
        recommend(V1_SEARCHER, V1.values(), V1_HIST, limit=limit)


def test_empty_candidates():
    out = recommend(V1_SEARCHER, [])
    assert out.items == () and out.empty_reason == "no_eligible_candidates"


def test_pending_request_excluded_either_direction():  # v0 test_exclude_ids
    s, c = shop(1), shop(2)
    for status in ("pending",):
        out = recommend(s, [c], {2: PairHistory((status,))})
        assert out.items == () and out.empty_reason == "no_eligible_candidates"
    assert ids(recommend(s, [c], {2: PairHistory(("cancelled",))}).items) == [2]


def test_low_score_is_still_shown_with_general_fit():  # v0 test_zero_score_dropped (superseded)
    out = recommend(V1_SEARCHER, [V1[105]], V1_HIST)
    assert ids(out.items) == [105] and out.items[0].reason_codes == ("general_fit",)


def test_reasons_and_fixed_order():
    r = score(V1_SEARCHER, V1[109])
    assert reason_codes(r) == (
        "customer_overlap", "hot_time_overlap", "same_district", "mood_similar", "category_fit",
    )  # fmt: skip


def test_every_recommendation_has_a_reason():
    out = rank_candidates(V1_SEARCHER, V1.values(), V1_HIST)
    assert all(i.reason_codes for i in out)


def test_open_post_bonus_changes_ranking():  # v0 open_to_collab bonus
    s = V1_SEARCHER
    plain = dataclasses.replace(V1[106], open_post=False)
    assert score(s, plain).score4 < score(s, V1[106]).score4
    assert ids(rank_candidates(s, [V1[102], plain]))[0] == 102
    assert ids(rank_candidates(s, [V1[102], V1[106]]))[0] == 106


def test_open_post_bonus_is_capped():  # v0 test_open_to_collab_cannot_rescue_zero_overlap
    c = P(W["V2_cap"]["candidates"][0])
    assert score(V1_SEARCHER, c).score4 == 1.0


def test_same_category_candidate_appears_with_half_category_score():
    """Replaced per D-57/D-67 (2026-11-23): same-category exclusion was abolished; same-category pairs score s_cat = 0.5 and may be shown."""
    assert ids(recommend(V1_SEARCHER, [V1[106]], V1_HIST).items) == [106]
    assert score(V1_SEARCHER, V1[106]).s_cat == 0.5


def test_searcher_itself_never_appears():
    twin = dataclasses.replace(V1_SEARCHER, category="flower")
    assert recommend(V1_SEARCHER, [twin, V1[101]]).items[0].business_id == 101
    assert ids(recommend(V1_SEARCHER, [V1_SEARCHER]).items) == []


def test_pool_invariants_for_every_searcher():  # v0 test_sample_dataset_all_targets
    pool = {**V1, **{k + 1000: dataclasses.replace(v, id=k + 1000) for k, v in SEED.items()}}
    for s in pool.values():
        out = recommend(s, pool.values())
        got = ids(out.items)
        assert len(got) <= 3 and s.id not in got
        assert all(i.reason_codes for i in out.items)
        assert out == recommend(s, pool.values())
        keys = [(-i.internal.score4, i.business_id) for i in out.items]
        assert keys == sorted(keys)


# ---- eligibility / tiers (new in v1.2) --------------------------------------------------


def test_searcher_missing_fields_in_order():
    s = dataclasses.replace(V1_SEARCHER, category="", hot_times=frozenset(), district="")
    out = recommend(s, V1.values(), V1_HIST)
    assert out.items == () and out.empty_reason == "profile_incomplete"
    assert out.missing_fields == ("category", "hot_times", "district")


def test_in_progress_project_excluded_completed_not():
    s, c = shop(1), shop(2)
    assert recommend(s, [c], {2: PairHistory(project_status="in_progress")}).items == ()
    assert ids(recommend(s, [c], {2: PairHistory(project_status="completed")}).items) == [2]


def test_rejected_and_accepted_are_deprioritized_only_accepted_is_past_collab():
    s = shop(1)
    cs = [shop(2), shop(3), shop(4)]
    h = {2: PairHistory(("rejected",)), 3: PairHistory(("accepted",))}
    out = rank_candidates(s, cs, h)
    assert ids(out) == [4, 2, 3]
    assert [i.past_collaboration for i in out] == [False, False, True]


# ---- answer sheet -----------------------------------------------------------------------


def test_v1_exclusions():
    got = ids(rank_candidates(V1_SEARCHER, V1.values(), V1_HIST))
    for ex in (100, 107, 108, 110, 111):
        assert ex not in got


def test_v1_full_order_and_top3():
    full = rank_candidates(V1_SEARCHER, V1.values(), V1_HIST)
    assert ids(full) == W["V1"]["expected_full_order"]
    assert ids(recommend(V1_SEARCHER, V1.values(), V1_HIST).items) == W["V1"]["expected_top3"]


def test_v1_deprioritized_and_past_collaboration():
    full = {i.business_id: i for i in rank_candidates(V1_SEARCHER, V1.values(), V1_HIST)}
    assert {i for i, x in full.items() if x.internal.deprioritized} == {104, 109}
    order = ids(list(full.values()))
    assert order.index(109) < order.index(104)
    assert {i for i, x in full.items() if x.past_collaboration} == {109}


def test_v1_reason_codes_match_sheet():
    full = {i.business_id: i for i in rank_candidates(V1_SEARCHER, V1.values(), V1_HIST)}
    for i, item in full.items():
        assert list(item.reason_codes) == V1_RAW[i]["expected"]["reason_codes"], i


def test_v1_tie_102_before_103():
    order = ids(rank_candidates(V1_SEARCHER, V1.values(), V1_HIST))
    assert order.index(102) < order.index(103)


def test_v2_cap():
    cand = W["V2_cap"]["candidates"][0]
    out = recommend(V1_SEARCHER, [P(cand)], {cand["id"]: H(cand)})
    assert ids(out.items) == W["V2_cap"]["expected_top3"]
    assert list(out.items[0].reason_codes) == cand["expected"]["reason_codes"]


def test_v3_under_three():
    w = W["V3_under_three"]
    out = recommend(V1_SEARCHER, [V1[i] for i in w["candidates_from_V1"]], V1_HIST)
    assert ids(out.items) == w["expected_top3"]


def test_v4_none_eligible():
    w = W["V4_none_eligible"]
    out = recommend(V1_SEARCHER, [V1[i] for i in w["candidates_from_V1"]], V1_HIST)
    assert ids(out.items) == [] and out.empty_reason == w["expected_empty_reason"]


def test_v5_searcher_incomplete():
    w = W["V5_searcher_incomplete"]
    s = dataclasses.replace(V1_SEARCHER, hot_times=frozenset())
    out = recommend(s, [V1[i] for i in w["candidates_from_V1"]], V1_HIST)
    assert ids(out.items) == [] and out.empty_reason == w["expected_empty_reason"]
    assert list(out.missing_fields) == w["expected_missing_fields"]


def test_v6_full_tie_orders_by_id():
    w = W["V6_full_tie"]
    cs = [dataclasses.replace(V1[105], id=i) for i in w["input_ids"]]
    assert w["input_ids"] == [302, 301]
    assert ids(recommend(V1_SEARCHER, cs).items) == w["expected_top3"]


def test_seed_demo():
    w = W["SEED_demo"]
    full = rank_candidates(SEED_SEARCHER, SEED.values(), SEED_HIST)
    assert ids(full) == w["expected_full_order"]
    assert 3 not in ids(full)
    out = recommend(SEED_SEARCHER, SEED.values(), SEED_HIST)
    assert ids(out.items) == w["expected_top3"]
    for item in out.items:
        assert list(item.reason_codes) == SEED_RAW[item.business_id]["expected"]["reason_codes"]


def test_c4_c5_c9_boundary_reasons():
    a = shop(1, target_customers=frozenset(C["C4_cust_boundary"]["a"]))
    b = shop(2, target_customers=frozenset(C["C4_cust_boundary"]["b"]))
    assert C["C4_cust_boundary"]["reason"] in reason_codes(score(a, b))
    a = shop(1, hot_times=frozenset(C["C5_hot_boundary"]["a"]))
    b = shop(2, hot_times=frozenset(C["C5_hot_boundary"]["b"]))
    assert C["C5_hot_boundary"]["reason"] in reason_codes(score(a, b))
    m = C["C9_mood_boundary"]
    a = shop(1, mood_tags=frozenset(m["chips"]))
    b = shop(2, photo_mood=m["photo_mood"])
    assert m["reason"] in reason_codes(score(a, b))


@pytest.mark.parametrize("case", C["C6_cat"], ids=lambda c: "-".join(c["pair"]))
def test_c6_category_reason(case):
    a, b = shop(1, category=case["pair"][0]), shop(2, category=case["pair"][1])
    codes = reason_codes(score(a, b))
    if case["reason"] is None:
        assert "category_fit" not in codes
    else:
        assert case["reason"] in codes


def test_public_entry_is_v12():
    assert public_entry.recommend is recommend


# ---- answer sheet P3 determinism / P4 order invariant ------------------------------------

_V1_PERM = [105, 111, 103, 109, 100, 107, 101, 110, 104, 102, 108, 106]  # fixed, no randomness
_SEED_PERM = [9, 4, 10, 7, 2, 8, 3, 5, 6]
_P3 = {
    "V1": (V1_SEARCHER, V1, V1_HIST, _V1_PERM),
    "SEED_demo": (SEED_SEARCHER, SEED, SEED_HIST, _SEED_PERM),
}


def _snapshot(out):
    return (
        [
            (i.business_id, i.reason_codes, i.past_collaboration, i.internal.score4)
            for i in out.items
        ],
        out.empty_reason,
    )


@pytest.mark.parametrize("world", _P3)
def test_p3_same_input_same_output_100_runs(world):
    s, pool, hist, _ = _P3[world]
    first = recommend(s, pool.values(), hist)
    first_snap = _snapshot(first)
    for _ in range(100):
        again = recommend(s, pool.values(), hist)
        assert again == first and _snapshot(again) == first_snap


@pytest.mark.parametrize("world", _P3)
def test_p3_candidate_input_order_does_not_change_result(world):
    s, pool, hist, perm = _P3[world]
    assert sorted(perm) == sorted(pool)
    orders = {
        "fixture": list(pool.values()),
        "reversed": list(reversed(pool.values())),
        "permuted": [pool[i] for i in perm],
    }
    expected = W[world]
    results = {k: recommend(s, v, hist) for k, v in orders.items()}
    fulls = {k: ids(rank_candidates(s, v, hist)) for k, v in orders.items()}
    for k in orders:
        assert ids(results[k].items) == expected["expected_top3"], k
        assert fulls[k] == expected["expected_full_order"], k
        assert results[k] == results["fixture"], k


def test_p4_order_invariant_within_deprioritized_tier():
    rank = {"good": 0, "okay": 1, "bad": 2}
    full = rank_candidates(V1_SEARCHER, V1.values(), V1_HIST)
    for tier in (True, False):
        labels = [
            rank[V1_RAW[i.business_id]["expected"]["label"]]
            for i in full
            if i.internal.deprioritized is tier
        ]
        assert labels and labels == sorted(labels), tier
