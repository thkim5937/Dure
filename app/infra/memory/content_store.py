from itertools import count

from app.domain.ai import ContentDraft, IdeaDraft


class InMemoryContentStore:
    """Ideas and generated contents linked to collab requests (integer ids)."""

    def __init__(self) -> None:
        self._idea_ids, self._content_ids = count(1), count(1)
        self._ideas: dict[int, dict[int, IdeaDraft]] = {}  # request_id -> idea_id -> idea
        self._selected: dict[int, int] = {}  # request_id -> idea_id
        self._contents: dict[int, dict] = {}

    def save_ideas(self, request_id: int, ideas: list[IdeaDraft]) -> dict[int, IdeaDraft]:
        self._selected.pop(request_id, None)
        self._ideas[request_id] = {next(self._idea_ids): i for i in ideas}
        return self._ideas[request_id]

    def select(self, request_id: int, idea_id: int) -> bool:
        """Unselect any previous idea, select this one. False if it is not this request's idea."""
        if idea_id not in self._ideas.get(request_id, {}):
            return False
        self._selected[request_id] = idea_id
        return True

    def selected(self, request_id: int) -> IdeaDraft | None:
        idea_id = self._selected.get(request_id)
        return None if idea_id is None else self._ideas[request_id][idea_id]

    def save_content(self, request_id: int, format: str, draft: ContentDraft) -> int:
        content_id = next(self._content_ids)
        self._contents[content_id] = {"request_id": request_id, "format": format, "draft": draft}
        return content_id
