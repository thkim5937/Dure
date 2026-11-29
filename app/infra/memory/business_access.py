from app.domain.repositories import BusinessAccess


class InMemoryBusinessAccess:
    def __init__(self, businesses: dict[int, BusinessAccess] | None = None) -> None:
        self._businesses = dict(businesses or {})

    def get_business_access(self, business_id: int) -> BusinessAccess | None:
        return self._businesses.get(business_id)
