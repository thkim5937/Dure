from itertools import combinations
from pathlib import Path

import pytest
import yaml

from app.domain import recommendation_v12_rules as r
from app.domain.recommendation_v12 import ShopProfile, s_cat

SHEET = Path(__file__).parent / "fixtures" / "recommendation_v1_2_answer_sheet.yaml"


SCORED = tuple(c for c in r.CATEGORIES if c != "other")


def _compat(a: str, b: str) -> float:
    return r.CATEGORY_COMPAT[frozenset((a, b))]


def test_symmetry_both_orders():
    for a, b in combinations(SCORED, 2):
        assert _compat(a, b) == _compat(b, a)


def test_55_pairs_complete_no_diagonal():
    assert len(SCORED) == 11
    assert len(r.CATEGORY_COMPAT) == 55
    assert set(r.CATEGORY_COMPAT) == {frozenset(p) for p in combinations(SCORED, 2)}
    assert all(len(k) == 2 for k in r.CATEGORY_COMPAT)


def _shop(category: str) -> ShopProfile:
    return ShopProfile(1, category, frozenset(), frozenset(), None, frozenset(), "", frozenset(), False)


def test_other_has_no_pair_scores_and_scores_neutral():
    assert "other" in r.CATEGORIES
    assert not any("other" in k for k in r.CATEGORY_COMPAT)
    for c in r.CATEGORIES:
        for a, b in ((c, "other"), ("other", c)):
            assert s_cat(_shop(a), _shop(b)) == r.COMPAT_NEUTRAL


def test_values_in_unit_range():
    assert all(0.0 <= v <= 1.0 for v in r.CATEGORY_COMPAT.values())


def test_f_and_b_invariant():
    assert r.F_AND_B <= set(SCORED)
    internal = [_compat(a, b) for a, b in combinations(sorted(r.F_AND_B), 2)]
    vs_fitness = [_compat(a, "fitness") for a in r.F_AND_B]
    assert min(internal) == 0.4
    assert max(vs_fitness) == 0.3
    assert min(internal) > max(vs_fitness)


def test_weights_sum_to_one():
    total = r.W_CAT + r.W_CUST + r.W_MOOD + r.W_HOT + r.W_LOC + r.W_COLLAB
    assert total == pytest.approx(1.0)
    assert 5 * 0.18 + 0.10 == pytest.approx(1.0)


@pytest.mark.parametrize(
    ("a", "b", "v"),
    [("bakery", "flower", 0.8), ("bakery", "pottery", 0.6),
     ("bakery", "restaurant", 0.5), ("bar", "fitness", 0.1)],
)  # fmt: skip
def test_spot_checks(a, b, v):
    assert _compat(a, b) == v == _compat(b, a)


def _collect(node, found):
    if isinstance(node, dict):
        for k, v in node.items():
            found.setdefault(k, []).append(v)
            _collect(v, found)
    elif isinstance(node, list):
        for v in node:
            _collect(v, found)


def test_answer_sheet_values_are_in_catalogs():
    found: dict = {}
    _collect(yaml.safe_load(SHEET.read_text(encoding="utf-8")), found)

    def flat(key):
        out = set()
        for v in found.get(key, []):
            if isinstance(v, list):
                out.update(x for x in v if isinstance(x, str))
            elif isinstance(v, str):
                out.add(v)
        return out

    # photo_mood keys are mood tags too
    photo_keys = {k for d in found.get("photo_mood", []) if isinstance(d, dict) for k in d}
    assert flat("category") and flat("target_customers") and flat("collab_types")  # guard
    assert flat("category") <= set(r.CATEGORIES)
    assert flat("target_customers") <= set(r.TARGET_CUSTOMER_VALUES)
    assert (flat("mood_tags") | photo_keys) <= set(r.MOOD_TAG_VALUES)
    assert flat("hot_times") <= set(r.TIME_SLOTS)
    assert flat("collab_types") <= {str(c) for c in r.COLLAB_TYPES}
