"""Recommendation v1.2 component scores and score combination (PRD 14.A.3, BR-REQ-18, D-68).

Pure domain. No eligibility, exclusion, ordering or reason codes here.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.domain.recommendation_v12_rules import (
    CATEGORY_COMPAT,
    COLLAB_NEUTRAL,
    COMPAT_NEUTRAL,
    NO_PHOTO_FACTOR,
    OPEN_POST_BONUS,
    SCORE_CAP,
    W_CAT,
    W_COLLAB,
    W_CUST,
    W_HOT,
    W_LOC,
    W_MOOD,
)

_PERIODS = ("morning", "afternoon", "evening")


@dataclass(frozen=True)
class ShopProfile:
    id: int
    category: str
    target_customers: frozenset[str]
    mood_tags: frozenset[str]
    photo_mood: Mapping[str, float] | None
    hot_times: frozenset[str]
    district: str
    collab_types: frozenset[str]
    open_post: bool


@dataclass(frozen=True)
class ScoreResult:
    s_cat: float
    s_cust: float
    s_mood: float
    s_hot: float
    s_loc: float
    s_collab: float
    mean: float
    base4: float
    score4: float


def round_half_up(x: float, places: int = 4) -> float:
    # repr() gives the shortest decimal for the float, so 0.30666666666666664 and
    # 0.3066666666666667 both land on the same decimal before rounding.
    q = Decimal(1).scaleb(-places)
    return float(Decimal(repr(x)).quantize(q, rounding=ROUND_HALF_UP))


def _jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    union = a | b
    return len(a & b) / len(union) if union else 0.0


def s_cat(a: ShopProfile, b: ShopProfile) -> float:
    if a.category == b.category:
        return COMPAT_NEUTRAL
    return CATEGORY_COMPAT.get(frozenset((a.category, b.category)), COMPAT_NEUTRAL)


def s_cust(a: ShopProfile, b: ShopProfile) -> float:
    return _jaccard(a.target_customers, b.target_customers)


def s_mood(a: ShopProfile, b: ShopProfile) -> float:
    chips = a.mood_tags
    if not chips:
        return 0.0
    if b.photo_mood is not None:
        return sum(b.photo_mood.get(c, 0.0) for c in chips) / len(chips)
    return sum(c in b.mood_tags for c in chips) / len(chips) * NO_PHOTO_FACTOR


def _adjacent(slot: str, others: frozenset[str]) -> bool:
    day, _, period = slot.partition("_")
    i = _PERIODS.index(period)
    return any(f"{day}_{_PERIODS[j]}" in others for j in (i - 1, i + 1) if 0 <= j < len(_PERIODS))


def s_hot(a: ShopProfile, b: ShopProfile) -> float:
    union = a.hot_times | b.hot_times
    if not union:
        return 0.0
    total = 0.0
    for slot in union:
        if slot in a.hot_times and slot in b.hot_times:
            total += 1.0
        elif _adjacent(slot, b.hot_times if slot in a.hot_times else a.hot_times):
            total += 0.5
    return total / len(union)


def s_loc(a: ShopProfile, b: ShopProfile) -> float:
    return float("".join(a.district.split()) == "".join(b.district.split()))


def s_collab(a: ShopProfile, b: ShopProfile) -> float:
    if not a.collab_types or not b.collab_types:
        return COLLAB_NEUTRAL
    return _jaccard(a.collab_types, b.collab_types)


def score(a: ShopProfile, b: ShopProfile) -> ScoreResult:
    cat, cust, mood, hot, loc, collab = (
        s_cat(a, b), s_cust(a, b), s_mood(a, b), s_hot(a, b), s_loc(a, b), s_collab(a, b),
    )  # fmt: skip
    mean = (
        W_CAT * cat + W_CUST * cust + W_MOOD * mood + W_HOT * hot + W_LOC * loc + W_COLLAB * collab
    )
    final = min(SCORE_CAP, mean + OPEN_POST_BONUS) if b.open_post else mean
    return ScoreResult(
        cat, cust, mood, hot, loc, collab, mean, round_half_up(mean), round_half_up(final)
    )
