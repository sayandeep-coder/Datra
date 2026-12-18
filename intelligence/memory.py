"""Bounded, isolated session memory: intent, normalized filters, short summary.

In-memory only (offline development). Optional PostgreSQL persistence is a design
note in docs/phase2_architecture.md (separate writer limited to its own schema).
Stores no secrets and no personal records (questions are redacted and truncated).
"""
from __future__ import annotations

import re
import threading
import uuid
from collections import deque
from dataclasses import dataclass, field

from analytics.cleaning import redact_text

_SESSION_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


def new_session_id() -> str:
    return uuid.uuid4().hex


def valid_session_id(session_id: str) -> bool:
    return bool(_SESSION_RE.match(session_id or ""))


@dataclass
class SessionState:
    intent: str | None = None
    metric: str | None = None
    filters: dict = field(default_factory=dict)
    date_range: str | None = None
    turns: deque = field(default_factory=lambda: deque(maxlen=4))


class SessionMemory:
    def __init__(self, max_summary_chars: int = 800):
        self._data: dict = {}
        self._lock = threading.Lock()
        self.max_summary_chars = max_summary_chars

    def context_for(self, session_id: str) -> str:
        with self._lock:
            s = self._data.get(session_id)
            if not s:
                return ""
            parts = []
            if s.metric:
                parts.append(f"last metric: {s.metric}")
            if s.filters:
                parts.append("last filters: " + ", ".join(f"{k}={v}" for k, v in s.filters.items()))
            if s.date_range:
                parts.append(f"last date range: {s.date_range}")
            if s.turns:
                parts.append("recent questions: " + " | ".join(s.turns))
            return "; ".join(parts)[: self.max_summary_chars]

    def update(self, session_id: str, *, question: str, intent: str, metric=None, filters=None, date_range=None) -> None:
        with self._lock:
            s = self._data.setdefault(session_id, SessionState())
            s.intent = intent
            if metric:
                s.metric = metric
            if filters is not None:
                s.filters = {str(k)[:40]: (str(v)[:60] if v is not None else None) for k, v in list(filters.items())[:8]}
            if date_range:
                s.date_range = date_range
            s.turns.append(redact_text(question)[:160])

    def reset(self, session_id: str) -> None:
        with self._lock:
            self._data.pop(session_id, None)

    def sessions(self) -> int:
        with self._lock:
            return len(self._data)
