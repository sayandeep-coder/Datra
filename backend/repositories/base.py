"""Repository contract for chat persistence (conversations, messages, runs). Records are plain dicts with string UUIDs.

Two implementations: PostgresChatRepository (production, schema datra_app) and InMemoryChatRepository (tests / local dev).
Atomicity requirements live here so both behave the same: start_run and finish_run are single atomic operations.
"""
from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Protocol


class RepositoryError(RuntimeError):
    """Sanitized persistence failure (never carries SQL, parameters or connection details)."""

    code = "db_unavailable"


@dataclass
class StartResult:
    kind: str  # new | existing | busy | not_found | key_mismatch
    run: Optional[dict] = None


TERMINAL_RUN = {"completed", "failed", "cancelled", "interrupted"}
MAX_RESPONSE_BYTES = 400_000


def derive_title(text: str, limit: int = 60) -> str:
    """Deterministic short title: collapse whitespace, cut at a word boundary, add an ellipsis if shortened."""
    t = re.sub(r"\s+", " ", text or "").strip()
    if len(t) <= limit:
        return t or "New chat"
    cut = t[:limit].rsplit(" ", 1)[0] or t[:limit]
    return cut.rstrip(" ,;:-") + "…"


def encode_cursor(ts: datetime, id_: str) -> str:
    return base64.urlsafe_b64encode(json.dumps([ts.isoformat(), str(id_)]).encode()).decode().rstrip("=")


def decode_cursor(cur: str) -> tuple:
    try:
        raw = base64.urlsafe_b64decode(cur + "=" * (-len(cur) % 4))
        ts, id_ = json.loads(raw)
        return datetime.fromisoformat(ts), str(id_)
    except Exception:
        raise ValueError("bad_cursor") from None


class ChatRepository(Protocol):
    # conversations
    def create_conversation(self, title: str, title_source: str = "auto") -> dict: ...
    def get_conversation(self, conv_id: str) -> Optional[dict]: ...
    def list_conversations(self, limit: int, cursor: Optional[str], search: Optional[str], archived: bool) -> tuple: ...
    def update_conversation(self, conv_id: str, title: Optional[str], archived: Optional[bool]) -> Optional[dict]: ...
    def delete_conversation(self, conv_id: str) -> str: ...  # deleted | not_found | active
    # messages
    def list_messages(self, conv_id: str, after: int, limit: int) -> list: ...
    def recent_turns(self, conv_id: str, n: int) -> list: ...  # [(user_text, response_dict)] oldest first, completed only
    # runs
    def start_run(self, conv_id: str, text: str, key: str, request_hash: str, title: str, stale_s: int) -> StartResult: ...
    def get_run(self, run_id: str) -> Optional[dict]: ...
    def get_message(self, message_id: str) -> Optional[dict]: ...
    def heartbeat(self, run_id: str) -> None: ...
    def request_cancel(self, run_id: str) -> Optional[dict]: ...
    def cancel_requested(self, run_id: str) -> bool: ...
    def finish_run(self, run_id: str, status: str, text: str, response: Optional[dict], msg_status: str,
                   error_code: Optional[str], usage: Optional[dict]) -> bool: ...
    def interrupt_stale(self, stale_s: int) -> int: ...
    def ping(self) -> bool: ...
