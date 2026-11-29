import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime

from app.domain.recommendation_v12 import RecommendationItem
from app.domain.repositories import Snapshot, SnapshotEntry, score4


class InMemoryRecommendationSnapshotRepository:
    def __init__(self, clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._clock = clock
        self._latest: dict[int, Snapshot] = {}
        self._next_id = 1

    def save(self, searcher_id: int, items: Sequence[RecommendationItem], model_version: str) -> Snapshot:
        if not items:
            raise ValueError("empty recommendation lists are not stored")
        entries = []
        for rank, item in enumerate(items, 1):
            entries.append(
                SnapshotEntry(self._next_id, item.business_id, rank, score4(item), tuple(item.reason_codes), item.past_collaboration)
            )
            self._next_id += 1
        snap = Snapshot(str(uuid.uuid4()), self._clock(), tuple(entries))
        self._latest[searcher_id] = snap
        return snap

    def latest(self, searcher_id: int) -> Snapshot | None:
        return self._latest.get(searcher_id)
