"""AI provider port. Plain data in and out: no web, database or vendor imports."""

from dataclasses import dataclass
from typing import Protocol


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


class AIProvider(Protocol):
    def generate_request_message(
        self, sender_name: str, receiver_name: str, collaboration_types: tuple[str, ...]
    ) -> str: ...

    def generate_ideas(self, sender_name: str, receiver_name: str) -> list[IdeaDraft]:
        """Exactly three ideas."""
        ...

    def generate_content(self, idea: IdeaDraft, format: str) -> ContentDraft: ...
