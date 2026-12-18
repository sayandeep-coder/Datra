"""Conversation history use-cases (sidebar list/search, create, rename/archive/restore, delete, paged transcript)."""
from __future__ import annotations

from backend.repositories.base import decode_cursor
from backend.schemas.errors import ApiError, not_found
from backend.services.intelligence import thread_id_for
from backend.services.sse import message_view


class HistoryService:
    def __init__(self, repo, intelligence, default_title: str = "New chat"):
        self.repo, self.intelligence, self.default_title = repo, intelligence, default_title

    def create(self, title) -> dict:
        if title:
            return self.repo.create_conversation(title.strip(), "manual")
        return self.repo.create_conversation(self.default_title, "auto")

    def get(self, conv_id: str) -> dict:
        c = self.repo.get_conversation(conv_id)
        if not c:
            raise not_found("conversation")
        return c

    def list(self, limit: int, cursor, search, archived: bool) -> tuple:
        if cursor:
            try:
                decode_cursor(cursor)
            except ValueError:
                raise ApiError(400, "bad_cursor", "The cursor is not valid.") from None
        search = (search or "").strip()[:100] or None
        return self.repo.list_conversations(limit, cursor, search, archived)

    def patch(self, conv_id: str, title, archived) -> dict:
        c = self.repo.update_conversation(conv_id, title, archived)
        if not c:
            raise not_found("conversation")
        return c

    def delete(self, conv_id: str, confirm: bool) -> None:
        if not confirm:
            raise ApiError(400, "confirmation_required", "Add ?confirm=true to confirm deletion.")
        outcome = self.repo.delete_conversation(conv_id)
        if outcome == "not_found":
            raise not_found("conversation")
        if outcome == "active":
            raise ApiError(409, "run_active", "This conversation has an active run. Cancel it first, then delete.")
        self.intelligence.reset_thread(thread_id_for(conv_id))

    def messages(self, conv_id: str, after: int, limit: int) -> tuple:
        self.get(conv_id)
        rows = self.repo.list_messages(conv_id, after, limit + 1)
        nxt = rows[limit - 1]["sequence"] if len(rows) > limit else None
        return [message_view(m) for m in rows[:limit]], nxt
