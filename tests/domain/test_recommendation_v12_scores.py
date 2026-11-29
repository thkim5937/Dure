"""v1.2 component scores vs the independent answer sheet (D-88). Fixture is read-only."""

from pathlib import Path

import pytest
import yaml

from app.domain.recommendation_v12 import (
    ShopProfile,
    round_half_up,
    s_cat,
    s_collab,
    s_cust,
    s_hot,
    s_loc,
    s_mood,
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


def _shop(**kw) -> ShopProfile:
    base = {"id": 0, "category": "bakery", "district": "x"}
    return P({**base, **kw})


@pytest.mark.parametrize("c", C["C1_round_half_up"], ids=lambda c: repr(c["input"]))
def test_c1_round_half_up(c):
    assert round_half_up(c["input"], 4) == c["expected"]


def test_c2_mood_photo_vs_no_photo():
    c = C["C2_mood_photo_vs_no_photo"]
    a = _shop(mood_tags=c["chips"])
    assert s_mood(a, _shop(mood_tags=c["no_photo_tags"])) == c["expected_no_photo"]
    assert s_mood(a, _shop(photo_mood=c["photo_mood"])) == c["expected_photo"]


@pytest.mark.parametrize("case", C["C3_hot_times"]["cases"], ids=lambda c: "-".join(c["b"]))
def test_c3_hot_times(case):
    a = _shop(hot_times=C["C3_hot_times"]["a"])
    assert s_hot(a, _shop(hot_times=case["b"])) == case["expected"]


def test_c4_cust_boundary():
    c = C["C4_cust_boundary"]
    assert s_cust(_shop(target_customers=c["a"]), _shop(target_customers=c["b"])) == c["expected"]


def test_c5_hot_boundary():
    c = C["C5_hot_boundary"]
    assert s_hot(_shop(hot_times=c["a"]), _shop(hot_times=c["b"])) == c["expected"]


@pytest.mark.parametrize("c", C["C6_cat"], ids=lambda c: "-".join(c["pair"]))
def test_c6_cat(c):
    a, b = c["pair"]
    assert s_cat(_shop(category=a), _shop(category=b)) == c["expected"]


@pytest.mark.parametrize("c", C["C7_loc"], ids=lambda c: f"{c['a']}|{c['b']}")
def test_c7_loc(c):
    assert s_loc(_shop(district=c["a"]), _shop(district=c["b"])) == c["expected"]


@pytest.mark.parametrize("c", C["C8_collab"], ids=lambda c: f"{c['a']}|{c['b']}")
def test_c8_collab(c):
    assert s_collab(_shop(collab_types=c["a"]), _shop(collab_types=c["b"])) == c["expected"]


def test_c9_mood_boundary():
    c = C["C9_mood_boundary"]
    assert s_mood(_shop(mood_tags=c["chips"]), _shop(photo_mood=c["photo_mood"])) == c["expected"]


V1 = P(W["V1"]["searcher"])
_COMPONENTS = ("s_cat", "s_cust", "s_mood", "s_hot", "s_loc", "s_collab")
_FULL = [c for c in W["V1"]["candidates"] if "excluded" not in c["expected"]] + W["V2_cap"][
    "candidates"
]


@pytest.mark.parametrize("cand", _FULL, ids=lambda c: f"cand{c['id']}")
def test_candidate_scores(cand):
    r, exp = score(V1, P(cand)), cand["expected"]
    for name in _COMPONENTS:
        assert round_half_up(getattr(r, name), 4) == exp[name], name
    assert r.base4 == exp["base4"]
    assert r.score4 == exp["score4"]


_SEED = W["SEED_demo"]
_SEED_A = P(_SEED["searcher"])


@pytest.mark.parametrize("cand", _SEED["candidates"], ids=lambda c: f"seed{c['id']}")
def test_seed_demo_score4(cand):
    exp = cand["expected"]
    want = exp["score4"] if "score4" in exp else exp["score4_if_not_excluded"]
    assert score(_SEED_A, P(cand)).score4 == want
