"""Deterministic fictional world for memory mode. Ownership follows the real rule: owner_id = sub."""

import uuid

from app.domain.recommendation_v12 import PairHistory, ShopProfile
from app.domain.repositories import BusinessAccess

# Mirrors SEED_demo in tests/domain/fixtures/recommendation_v1_2_answer_sheet.yaml (ids 1-10).
# All verified, no photos, no open posts.
_W = "weekend_"


def _shop(i, name, cat, cust, mood, hot, district, collab) -> tuple[int, str, ShopProfile]:
    return i, name, ShopProfile(
        i, cat, frozenset(cust), frozenset(mood), None, frozenset(hot), district, frozenset(collab), False
    )


_SHOPS = (
    _shop(1, "온기 베이커리", "bakery", ("20s", "30s", "couples"), ("warm", "cozy"), (_W + "morning", _W + "afternoon"), "성수동", ("joint_product", "pop_up")),
    _shop(2, "들꽃 플라워", "flower", ("20s", "couples"), ("warm", "minimal"), (_W + "afternoon",), "성수동", ("joint_product",)),
    _shop(3, "모퉁이 카페", "cafe", ("20s", "30s"), ("cozy",), (_W + "morning", _W + "afternoon"), "성수동", ("pop_up",)),
    _shop(4, "결 공방", "pottery", ("couples", "families"), ("warm", "artistic"), (_W + "afternoon", _W + "evening"), "성수동", ("joint_event",)),
    _shop(5, "오후 갤러리", "gallery", ("20s", "students"), ("cozy", "quiet"), ("weekday_evening",), "망원동", ()),
    _shop(6, "소요 카페", "cafe", ("20s", "30s"), ("trendy",), (_W + "afternoon", _W + "evening"), "망원동", ("pop_up", "mutual_promotion")),
    _shop(7, "밀물 베이커리", "bakery", ("30s", "office_workers"), ("lively",), (_W + "evening", "weekday_evening"), "망원동", ("joint_event",)),
    _shop(8, "바람 꽃방", "flower", ("30s", "office_workers"), ("minimal",), ("weekday_morning", "weekday_evening"), "망원동", ("mutual_promotion",)),
    _shop(9, "한올 공방", "pottery", ("families", "40s_plus"), ("casual",), ("weekday_afternoon",), "성수동", ("joint_product", "joint_event")),
    _shop(10, "틈 갤러리", "gallery", ("couples", "tourists"), ("quiet", "artistic"), (_W + "afternoon",), "성수동", ("pop_up",)),
)
# Fixture: shop 3 has an accepted request from shop 1 and an in-progress project.
DEMO_PAIR_HISTORY = {3: PairHistory(("accepted",), "in_progress")}


def _fixed_uuid(i: int) -> str:
    return str(uuid.UUID(int=i))


def parse_demo_owners(raw: str | None) -> dict[int, str]:
    """"1:<uuid>,3:<uuid>" -> {1: uuid, 3: uuid}. Raises ValueError with a clear message."""
    owners: dict[int, str] = {}
    for part in (raw or "").split(","):
        part = part.strip()
        if not part:
            continue
        bid, sep, user = part.partition(":")
        try:
            if not sep:
                raise ValueError
            business_id, user_id = int(bid), str(uuid.UUID(user.strip()))
        except ValueError:
            raise ValueError(
                f"MEMORY_DEMO_OWNERS entry {part!r} must look like 'business_id:user_uuid'"
            ) from None
        if not 1 <= business_id <= 10:
            raise ValueError(f"MEMORY_DEMO_OWNERS business_id {business_id} must be in 1..10")
        owners[business_id] = user_id
    return owners


class DemoWorld:
    """Ten verified businesses; serves as both BusinessAccessReader and BusinessOwnership."""

    def __init__(self, owners: dict[int, str] | None = None) -> None:
        owners = owners or {}
        self.profiles = {i: p for i, _, p in _SHOPS}
        self.names = {i: n for i, n, _ in _SHOPS}
        self.categories = {i: p.category for i, p in self.profiles.items()}
        self.districts = {i: p.district for i, p in self.profiles.items()}
        self._owner = {i: owners.get(i, _fixed_uuid(i)) for i in range(1, 11)}

    @property
    def ids(self) -> list[int]:
        return sorted(self._owner)

    def get_business_access(self, business_id: int) -> BusinessAccess | None:
        owner = self._owner.get(business_id)
        return None if owner is None else BusinessAccess(owner, "verified")

    def owns(self, owner_id: str, business_id: int) -> bool:
        return self._owner.get(business_id) == owner_id
