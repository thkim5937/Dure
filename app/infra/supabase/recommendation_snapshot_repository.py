"""Supabase REST adapter for RecommendationSnapshotRepository, stored on collab_matches (E-10/E-11).

collab_matches has no batch column, so a list is the rows sharing match_reason.list_id (2026-11-28).
The DB assigns ids (identity ALWAYS): never sent. Only ints and a validated UUID reach the query string.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any

from app.domain.recommendation_v12 import RecommendationItem
from app.domain.repositories import Snapshot, SnapshotEntry, score4
from app.infra.supabase_rest import SupabaseRestClient

TABLE = "collab_matches"
SEARCHER_COLUMN = "business_a_id"  # assumption: a = searcher
RECOMMENDED_COLUMN = "business_b_id"  # assumption: b = recommended business
MODEL_VERSION = "v1.2"  # assumption: stored for every list
_PLACES = Decimal("0.0001")


def _int(value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError("ids must be ints")
    return value


def _entry(row: dict[str, Any]) -> SnapshotEntry:
    reason = row["match_reason"]
    return SnapshotEntry(
        match_id=row["id"],
        business_id=row[RECOMMENDED_COLUMN],
        rank=reason["rank"],
        score=Decimal(str(row["match_score"])).quantize(_PLACES),
        reason_codes=tuple(reason["reason_codes"]),
        past_collaboration=reason["past_collaboration"],
    )


def _snapshot(list_id: str, rows: list[dict[str, Any]]) -> Snapshot:
    entries = tuple(sorted((_entry(r) for r in rows), key=lambda e: e.rank))
    return Snapshot(list_id, datetime.fromisoformat(rows[0]["created_at"]), entries)


class SupabaseRecommendationSnapshotRepository:
    def __init__(self, client: SupabaseRestClient) -> None:
        self._client = client

    def save(self, searcher_id: int, items: Sequence[RecommendationItem], model_version: str) -> Snapshot:
        if not items:
            raise ValueError("empty recommendation lists are not stored")
        list_id = str(uuid.uuid4())
        rows = []
        for rank, item in enumerate(items, 1):
            score = score4(item)
            rows.append(
                {
                    SEARCHER_COLUMN: _int(searcher_id),
                    RECOMMENDED_COLUMN: _int(item.business_id),
                    "match_score": float(score),
                    "model_version": model_version,
                    "match_reason": {
                        "list_id": list_id,
                        "rank": rank,
                        "score": str(score),
                        "reason_codes": list(item.reason_codes),
                        "past_collaboration": item.past_collaboration,
                    },
                }
            )
        return _snapshot(list_id, self._client.insert(TABLE, rows))

    def latest(self, searcher_id: int) -> Snapshot | None:
        searcher = f"eq.{_int(searcher_id)}"
        head = self._client.select(
            TABLE,
            {"select": "match_reason", SEARCHER_COLUMN: searcher, "order": "created_at.desc,id.desc", "limit": "1"},
        )
        if not head:
            return None
        list_id = str(uuid.UUID(head[0]["match_reason"]["list_id"]))
        rows = self._client.select(
            TABLE,
            {
                "select": f"id,{RECOMMENDED_COLUMN},match_score,match_reason,created_at",
                SEARCHER_COLUMN: searcher,
                "match_reason->>list_id": f"eq.{list_id}",
            },
        )
        return _snapshot(list_id, rows) if rows else None
