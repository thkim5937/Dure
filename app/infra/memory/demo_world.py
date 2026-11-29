"""Deterministic fictional world for memory mode. Ownership follows the real rule: owner_id = sub."""

import uuid

from app.domain.repositories import BusinessAccess

CATEGORIES = ("bakery", "cafe", "florist", "bookstore", "gym", "salon", "restaurant", "studio", "gallery", "market")
DISTRICTS = ("달빛골목", "해돋이길", "별빛거리", "오솔길")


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
        self.names = {i: f"가게 {i}" for i in range(1, 11)}
        self.categories = {i: CATEGORIES[i - 1] for i in range(1, 11)}
        self.districts = {i: DISTRICTS[i % len(DISTRICTS)] for i in range(1, 11)}
        self._owner = {i: owners.get(i, _fixed_uuid(i)) for i in range(1, 11)}

    @property
    def ids(self) -> list[int]:
        return sorted(self._owner)

    def get_business_access(self, business_id: int) -> BusinessAccess | None:
        owner = self._owner.get(business_id)
        return None if owner is None else BusinessAccess(owner, "verified")

    def owns(self, owner_id: str, business_id: int) -> bool:
        return self._owner.get(business_id) == owner_id
