class NotConfiguredBusinessOwnership:
    """Deny everything until a database ownership adapter exists."""

    def owns(self, owner_id: str, business_id: int) -> bool:
        return False


class NotConfiguredBusinessAccess:
    """Default-deny: no business exists until a database adapter is wired."""

    def get_business_access(self, business_id: int):
        return None
