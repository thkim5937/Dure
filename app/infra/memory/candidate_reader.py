from collections.abc import Sequence

from app.domain.recommendation_v12 import PairHistory, ShopProfile
from app.domain.repositories import BusinessCard
from app.infra.memory.demo_world import DEMO_PAIR_HISTORY, DemoWorld


class InMemoryCandidateReader:
    """CandidateReader over the demo world (SEED_demo profiles and pair history)."""

    def __init__(self, world: DemoWorld) -> None:
        self._world = world

    def load_profile(self, business_id: int) -> ShopProfile | None:
        return self._world.profiles.get(business_id)

    def load_candidates(self, searcher_id: int) -> tuple[list[ShopProfile], dict[int, PairHistory]]:
        # ponytail: history is the fixture's seed pair (searcher 1 / shop 3) only.
        cands = [self._world.profiles[i] for i in self._world.ids if i != searcher_id]
        return cands, dict(DEMO_PAIR_HISTORY) if searcher_id == 1 else {}

    def load_cards(self, business_ids: Sequence[int]) -> dict[int, BusinessCard]:
        return {i: BusinessCard(self._world.names[i], None) for i in business_ids if i in self._world.names}
