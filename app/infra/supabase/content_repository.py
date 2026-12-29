"""Supabase REST adapter for CollabContentRepository (E-19, E-21, E-22) on collab_contents.

Single idea selection is enforced by the DB function nook_select_collab_idea (row lock + one transaction)
and the partial unique index nook_collab_contents_one_selected_idea. Only ints and enum values reach the query string.
"""

from collections.abc import Mapping, Sequence
from typing import Any

from app.core.errors import AppError, ErrorCode
from app.domain.repositories import Idea, NewIdea, NewPost, Post
from app.infra.supabase.collab_request_repository import _int
from app.infra.supabase_rest import SupabaseRestClient

TABLE = "collab_contents"
# Assumed mapping (confirm against the product spec):
IDEA_CONTENT_TYPE = "collab_idea"
POST_CONTENT_TYPE = "instagram"
POST_ASSET_FORMAT = "post"
CREATION_MODE = "ai"


def _internal() -> AppError:
    return AppError(ErrorCode.INTERNAL_ERROR, "Internal server error.")


def _idea(row: dict[str, Any]) -> Idea:
    return Idea(row["id"], row["collab_request_id"], row["title"], row["idea_text"], row["is_selected"])


def _post(row: dict[str, Any]) -> Post:
    return Post(row["id"], row["collab_request_id"], row["title"], row["marketing_copy"], tuple(row.get("hashtags") or ()))


class SupabaseCollabContentRepository:
    def __init__(self, client: SupabaseRestClient) -> None:
        self._client = client

    def add_ideas(self, request_id: int, ideas: Sequence[NewIdea], ai_metadata: Mapping[str, Any] | None) -> list[Idea]:
        if not ideas:
            return []
        rid = _int(request_id)
        rows = [
            {
                "collab_request_id": rid,
                "content_type": IDEA_CONTENT_TYPE,
                "creation_mode": CREATION_MODE,
                "title": i.title,
                "idea_text": i.idea_text,
                "ai_metadata": dict(ai_metadata) if ai_metadata is not None else None,
                "editable_payload": {},
            }
            for i in ideas
        ]
        return [_idea(r) for r in self._client.insert(TABLE, rows)]

    def _ideas_of(self, request_id: int) -> dict[str, str]:
        return {"collab_request_id": f"eq.{_int(request_id)}", "content_type": f"eq.{IDEA_CONTENT_TYPE}"}

    def list_ideas(self, request_id: int) -> list[Idea]:
        rows = self._client.select(TABLE, self._ideas_of(request_id) | {"order": "created_at.asc,id.asc"})
        return [_idea(r) for r in rows]

    def select_idea(self, request_id: int, idea_id: int) -> Idea | None:
        result = self._client.rpc("nook_select_collab_idea", {"p_request_id": _int(request_id), "p_idea_id": _int(idea_id)})
        if not isinstance(result, dict):
            raise _internal()
        if result.get("result") == "not_found":
            return None
        if result.get("result") != "ok":
            raise _internal()
        try:
            return _idea(result)
        except KeyError:
            raise _internal() from None

    def selected_idea(self, request_id: int) -> Idea | None:
        rows = self._client.select(
            TABLE, self._ideas_of(request_id) | {"is_selected": "is.true", "order": "created_at.asc,id.asc", "limit": "1"}
        )
        return _idea(rows[0]) if rows else None

    def add_post(
        self, request_id: int, post: NewPost, ai_metadata: Mapping[str, Any] | None, asset_format: str = POST_ASSET_FORMAT
    ) -> Post:
        row = {
            "collab_request_id": _int(request_id),
            "content_type": POST_CONTENT_TYPE,
            "asset_format": asset_format,
            "creation_mode": CREATION_MODE,
            "title": post.title,
            "marketing_copy": post.marketing_copy,
            "hashtags": list(post.hashtags),
            "ai_metadata": dict(ai_metadata) if ai_metadata is not None else None,
            "editable_payload": {},
        }
        return _post(self._client.insert(TABLE, [row])[0])
