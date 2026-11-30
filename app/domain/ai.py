"""AI provider port. Plain data in and out: no web, database or vendor imports."""

from dataclasses import dataclass
from typing import Protocol

from app.domain.recommendation_v12 import ShopProfile


@dataclass(frozen=True)
class IdeaDraft:
    title: str
    description: str
    expected_effect: str


@dataclass(frozen=True)
class ContentDraft:
    title: str
    body: str
    hashtags: tuple[str, ...]


@dataclass(frozen=True)
class ShopSummary:
    """The only shop data allowed to reach an AI provider (D-30, D-69). No names or identifiers."""

    category: str
    district: str
    target_customers: str
    mood_tags: tuple[str, ...]
    hot_times: tuple[str, ...]
    intro: str | None = None


def shop_summary_from_profile(profile: ShopProfile) -> ShopSummary:
    """Copy only the allowlisted fields. ShopProfile has no intro today; use one if it ever carries it."""
    return ShopSummary(
        category=profile.category,
        district=profile.district,
        target_customers=", ".join(sorted(profile.target_customers)),
        mood_tags=tuple(sorted(profile.mood_tags)),
        hot_times=tuple(sorted(profile.hot_times)),
        intro=getattr(profile, "intro", None),
    )


# Raised by real providers (M6-02+). The gateway maps them to the AI* errors below.
class ProviderTimeout(Exception): ...


class ProviderTransientError(Exception):
    """Provider 5xx or network failure."""


class ProviderRateLimited(Exception):
    """Provider 429 or billing/credit limit."""


class ProviderRejected(Exception):
    """Non-retryable provider 4xx (bad request, auth, permission)."""


class ProviderBadOutput(Exception):
    """Provider answered but the output is unparseable or incomplete."""


class AILimitExceeded(Exception):
    def __init__(self, limit: int):
        super().__init__("AI daily limit exceeded")
        self.limit = limit


class AITimeout(Exception): ...


class AIUnavailable(Exception): ...


class AIOutputInvalid(Exception):
    def __init__(self, op_name: str, cause_type: str):
        super().__init__("AI output invalid")
        self.op_name = op_name
        self.cause_type = cause_type


class AIProvider(Protocol):
    def generate_request_message(
        self,
        sender: ShopSummary,
        receiver: ShopSummary,
        collaboration_types: tuple[str, ...],
        *,
        timeout_s: float = 7.0,
    ) -> str: ...

    def generate_ideas(
        self,
        sender: ShopSummary,
        receiver: ShopSummary,
        collaboration_types: tuple[str, ...],
        message: str | None,
        *,
        timeout_s: float = 7.0,
    ) -> list[IdeaDraft]:
        """Exactly three ideas."""
        ...

    def generate_content(
        self, idea: IdeaDraft, sender: ShopSummary, receiver: ShopSummary, format: str, *, timeout_s: float = 7.0
    ) -> ContentDraft: ...
