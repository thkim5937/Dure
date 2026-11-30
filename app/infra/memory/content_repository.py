from collections.abc import Mapping, Sequence
from dataclasses import replace
from itertools import count
from typing import Any

from app.domain.repositories import Idea, NewIdea, NewPost, Post


class InMemoryCollabContentRepository:
    def __init__(self) -> None:
        self._ids = count(1)
        self._ideas: list[Idea] = []  # insertion order == created_at order
        self._posts: list[Post] = []

    def add_ideas(self, request_id: int, ideas: Sequence[NewIdea], ai_metadata: Mapping[str, Any] | None) -> list[Idea]:
        new = [Idea(next(self._ids), request_id, i.title, i.idea_text, False) for i in ideas]
        self._ideas.extend(new)
        return new

    def list_ideas(self, request_id: int) -> list[Idea]:
        return [i for i in self._ideas if i.request_id == request_id]

    def select_idea(self, request_id: int, idea_id: int) -> Idea | None:
        if not any(i.id == idea_id and i.request_id == request_id for i in self._ideas):
            return None
        self._ideas = [
            replace(i, is_selected=i.id == idea_id) if i.request_id == request_id else i for i in self._ideas
        ]
        return next(i for i in self._ideas if i.id == idea_id)

    def selected_idea(self, request_id: int) -> Idea | None:
        return next((i for i in self._ideas if i.request_id == request_id and i.is_selected), None)

    def add_post(
        self, request_id: int, post: NewPost, ai_metadata: Mapping[str, Any] | None, asset_format: str = "post"
    ) -> Post:
        stored = Post(next(self._ids), request_id, post.title, post.marketing_copy, tuple(post.hashtags))
        self._posts.append(stored)
        return stored
