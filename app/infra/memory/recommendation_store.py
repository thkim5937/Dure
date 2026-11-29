from app.infra.memory.demo_world import DemoWorld

REASONS = ("slow_time_overlap", "complementary_customers")


class InMemoryRecommendationStore:
    def __init__(self, world: DemoWorld, clock) -> None:
        self._world, self._clock = world, clock
        self._latest: dict[int, dict] = {}
        self._count = 0

    def _items(self, business_id: int) -> list[dict]:
        w = self._world
        others = [i for i in w.ids if i != business_id][:3]
        return [
            {
                "rank": n,
                "business_id": i,
                "business_name": w.names[i],
                "category": w.categories[i],
                "district": w.districts[i],
                "photo_url": None,
                "reason_codes": list(REASONS),
                "has_open_post": i % 2 == 0,
                "past_collaboration": False,
                "match_id": business_id * 1000 + i,
            }
            for n, i in enumerate(others, 1)
        ]

    def generate(self, business_id: int) -> dict:
        self._count += 1
        snap = {
            "snapshot_id": f"snap_{self._count:04d}",
            "created_at": self._clock(),
            "empty_reason": None,
            "missing_fields": [],
            "items": self._items(business_id),
        }
        self._latest[business_id] = snap
        return snap

    def latest(self, business_id: int) -> dict:
        return self._latest.get(business_id) or {
            "snapshot_id": "",
            "created_at": self._clock(),
            "empty_reason": "no_list_yet",
            "missing_fields": [],
            "items": [],
        }

    def reasons(self, business_id: int, counterpart_id: int) -> list[str]:
        return list(REASONS)
