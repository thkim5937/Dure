"""Supabase REST adapter for CandidateReader: builds v1.2 inputs from the DB (E-10).

At most one query per table per call. Only the columns below are selected (no business_number,
address or owner_id). Verification filtering lives here, not in the domain (PRD 14.A.2).

Collaboration types come from business_profiles.wanted_collaboration_types (DB-22); empty or
null -> empty set (s_collab = 0.5). DB gap (decided, see M3-03): no photo mood scores ->
photo_mood is None. Photos are still queried so has_photo can be wired into photo_mood later.
"""

from collections import defaultdict
from collections.abc import Sequence
from typing import Any

from app.domain.recommendation_v12 import PairHistory, ShopProfile
from app.domain.repositories import BusinessCard
from app.infra.supabase_rest import SupabaseRestClient

PROFILE_COLUMNS = "id,category,target_customers,mood_tags,hot_times,district,wanted_collaboration_types"


def _ids(values: list[int]) -> str:
    if any(isinstance(v, bool) or not isinstance(v, int) for v in values):
        raise TypeError("ids must be ints")
    return f"in.({','.join(map(str, values))})"


def _profile(row: dict[str, Any], open_post: bool = False) -> ShopProfile:
    return ShopProfile(
        id=row["id"],
        category=row["category"],
        target_customers=frozenset(row["target_customers"] or ()),
        mood_tags=frozenset(row["mood_tags"] or ()),
        photo_mood=None,
        hot_times=frozenset(row["hot_times"] or ()),
        district=row["district"] or "",  # "" = missing: the domain reports it as incomplete
        collab_types=frozenset(row.get("wanted_collaboration_types") or ()),
        open_post=open_post,
    )


class SupabaseCandidateReader:
    def __init__(self, client: SupabaseRestClient) -> None:
        self._client = client

    def load_profile(self, business_id: int) -> ShopProfile | None:
        if isinstance(business_id, bool) or not isinstance(business_id, int):
            raise TypeError("business_id must be an int")
        rows = self._client.select(
            "business_profiles", {"select": PROFILE_COLUMNS, "id": f"eq.{business_id}", "limit": "1"}
        )
        return _profile(rows[0]) if rows else None

    def load_candidates(self, searcher_id: int) -> tuple[list[ShopProfile], dict[int, PairHistory]]:
        if isinstance(searcher_id, bool) or not isinstance(searcher_id, int):
            raise TypeError("searcher_id must be an int")
        c = self._client
        rows = c.select(
            "business_profiles",
            {
                "select": PROFILE_COLUMNS,
                "verification_status": "eq.verified",
                "id": f"neq.{searcher_id}",
                "order": "id",
            },
        )
        if not rows:
            return [], {}
        ids = [r["id"] for r in rows]
        # has_photo = id in photo_ids; not used yet because the DB has no mood scores.
        c.select("business_photos", {"select": "business_id", "business_id": _ids(ids)})
        posts = c.select(
            "collab_posts",
            {"select": "business_id", "business_id": _ids(ids), "status": "eq.open"},
        )
        open_ids = {p["business_id"] for p in posts}
        candidates = [_profile(r, r["id"] in open_ids) for r in rows]

        s = searcher_id
        reqs = c.select(
            "collab_requests",
            {
                "select": "id,sender_business_id,receiver_business_id,status",
                "or": f"(sender_business_id.eq.{s},receiver_business_id.eq.{s})",
            },
        )
        statuses: dict[int, list[str]] = defaultdict(list)
        other_of: dict[int, int] = {}
        for r in reqs:
            other = r["receiver_business_id"] if r["sender_business_id"] == s else r["sender_business_id"]
            statuses[other].append(r["status"])
            other_of[r["id"]] = other
        projects = (
            c.select(
                "collab_projects",
                {"select": "request_id,status", "request_id": _ids(list(other_of))},
            )
            if other_of
            else []
        )
        proj: dict[int, str] = {}
        for p in projects:
            other, st = other_of[p["request_id"]], p["status"]
            if st == "in_progress" or (st == "completed" and other not in proj):
                proj[other] = st
        history = {
            i: PairHistory(tuple(statuses[i]), proj.get(i))
            for i in ids
            if i in statuses
        }
        return candidates, history

    def load_cards(self, business_ids: Sequence[int]) -> dict[int, BusinessCard]:
        ids = list(business_ids)
        if not ids:
            return {}
        c = self._client
        names = c.select("business_profiles", {"select": "id,business_name", "id": _ids(ids)})
        photos = c.select(
            "business_photos",
            {"select": "business_id,image_url", "business_id": _ids(ids), "order": "display_order,id"},
        )
        first: dict[int, str] = {}
        for p in photos:
            first.setdefault(p["business_id"], p["image_url"])
        return {r["id"]: BusinessCard(r["business_name"], first.get(r["id"])) for r in names}
