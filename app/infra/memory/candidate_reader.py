from app.domain.recommendation_v12 import PairHistory, ShopProfile
from app.infra.memory.demo_world import DemoWorld


class InMemoryCandidateReader:
    """CandidateReader over the demo world: bare profiles (no tags/times), no pair history."""

    def __init__(self, world: DemoWorld) -> None:
        self._world = world

    def _profile(self, i: int) -> ShopProfile:
        w = self._world
        return ShopProfile(i, w.categories[i], frozenset(), frozenset(), None, frozenset(),
                           w.districts[i], frozenset(), i % 2 == 0)

    def load_profile(self, business_id: int) -> ShopProfile | None:
        return self._profile(business_id) if business_id in self._world.ids else None

    def load_candidates(self, searcher_id: int) -> tuple[list[ShopProfile], dict[int, PairHistory]]:
        return [self._profile(i) for i in self._world.ids if i != searcher_id], {}
