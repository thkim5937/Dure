"""Recommendation v1.2: component scores, eligibility, exclusion, tiers, ordering, top-3 and
reason codes (PRD 14.A.2-A.6, BR-REQ-16..19/21, D-68, D-92, D-105).

Pure domain. Verification status is NOT checked here (adapter/API responsibility, PRD 14.A.2).
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.domain.recommendation_v12_rules import (
    CATEGORY_COMPAT,
    COLLAB_NEUTRAL,
    COMPAT_NEUTRAL,
    LIST_SIZE,
    NO_PHOTO_FACTOR,
    OPEN_POST_BONUS,
    REASON_CAT_MIN,
    REASON_CUST_MIN,
    REASON_HOT_MIN,
    REASON_LOC_EXACT,
    REASON_MOOD_MIN,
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


# ---- list builder -------------------------------------------------------------------------

_REQUIRED_FIELDS = ("category", "target_customers", "mood_tags", "hot_times", "district")


@dataclass(frozen=True)
class PairHistory:
    """Per-candidate history with the searcher, requests in either direction."""

    request_statuses: tuple[str, ...] = ()  # pending / accepted / rejected / cancelled
    project_status: str | None = None  # None / in_progress / completed


@dataclass(frozen=True)
class ItemInternals:
    """For later storage only. Never part of an API response."""

    score4: float
    scores: ScoreResult
    deprioritized: bool


@dataclass(frozen=True)
class RecommendationItem:
    # Public: what an API response may expose.
    business_id: int
    reason_codes: tuple[str, ...]
    past_collaboration: bool
    # Internal: storage only.
    internal: ItemInternals


@dataclass(frozen=True)
class RecommendationList:
    items: tuple[RecommendationItem, ...]
    empty_reason: str | None = None  # profile_incomplete / no_eligible_candidates
    missing_fields: tuple[str, ...] = ()


def missing_fields(p: ShopProfile) -> tuple[str, ...]:
    return tuple(f for f in _REQUIRED_FIELDS if not getattr(p, f))


def reason_codes(r: ScoreResult) -> tuple[str, ...]:
    # (code, component, hit) in tie-break order; sort is stable.
    table = (
        ("category_fit", r.s_cat, r.s_cat >= REASON_CAT_MIN),
        ("customer_overlap", r.s_cust, r.s_cust >= REASON_CUST_MIN),
        ("mood_similar", r.s_mood, r.s_mood >= REASON_MOOD_MIN),
        ("hot_time_overlap", r.s_hot, r.s_hot >= REASON_HOT_MIN),
        ("same_district", r.s_loc, r.s_loc == REASON_LOC_EXACT),
    )
    hits = sorted((t for t in table if t[2]), key=lambda t: -round_half_up(t[1], 4))
    return tuple(t[0] for t in hits) or ("general_fit",)


def rank_candidates(
    searcher: ShopProfile,
    candidates: Iterable[ShopProfile],
    history: Mapping[int, PairHistory] | None = None,
) -> list[RecommendationItem]:
    """All eligible candidates in final order, before cutting to LIST_SIZE."""
    history = history or {}
    ranked: list[tuple[tuple, RecommendationItem]] = []
    for c in candidates:
        h = history.get(c.id, PairHistory())
        if (
            c.id == searcher.id
            or "pending" in h.request_statuses
            or h.project_status == "in_progress"
            or missing_fields(c)
        ):
            continue
        res = score(searcher, c)
        depri = any(s in ("rejected", "accepted") for s in h.request_statuses)
        item = RecommendationItem(
            c.id,
            reason_codes(res),
            "accepted" in h.request_statuses,
            ItemInternals(res.score4, res, depri),
        )
        key = (depri, -res.score4, -round_half_up(res.s_cust, 4), c.id)
        ranked.append((key, item))
    return [item for _, item in sorted(ranked, key=lambda t: t[0])]


def recommend(
    searcher: ShopProfile,
    candidates: Iterable[ShopProfile],
    history: Mapping[int, PairHistory] | None = None,
) -> RecommendationList:
    missing = missing_fields(searcher)
    if missing:
        return RecommendationList((), "profile_incomplete", missing)
    top = rank_candidates(searcher, candidates, history)[:LIST_SIZE]
    return RecommendationList(tuple(top), None if top else "no_eligible_candidates")
