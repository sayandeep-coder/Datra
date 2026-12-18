"""In-memory ChatRepository: same semantics as PostgreSQL (atomic start/finish, one active run per conversation,
idempotency keys, cascade delete). For offline tests and local development only; data is lost on restart."""
from __future__ import annotations

import copy
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from .base import MAX_RESPONSE_BYTES, StartResult, decode_cursor, encode_cursor

import json


_clock_lock = threading.Lock()
_last = datetime.min.replace(tzinfo=timezone.utc)


def _now() -> datetime:
    """UTC, strictly increasing: coarse OS clocks must not produce equal timestamps (activity ordering stays deterministic)."""
    global _last
    with _clock_lock:
        t = datetime.now(timezone.utc)
        _last = t if t > _last else _last + timedelta(microseconds=1)
        return _last


class InMemoryChatRepository:
    def __init__(self):
        self._lock = threading.RLock()
        self.conversations: dict = {}
        self.messages: dict = {}
        self.runs: dict = {}

    # ------------------------------------------------------------ conversations
    def create_conversation(self, title: str, title_source: str = "auto") -> dict:
        with self._lock:
            now = _now()
            c = {"id": str(uuid.uuid4()), "title": title, "title_source": title_source, "created_at": now, "updated_at": now,
                 "last_message_at": now, "archived_at": None}
            self.conversations[c["id"]] = c
            return copy.deepcopy(c)

    def get_conversation(self, conv_id: str) -> Optional[dict]:
        with self._lock:
            c = self.conversations.get(conv_id)
            return copy.deepcopy(c) if c else None

    def list_conversations(self, limit: int, cursor: Optional[str], search: Optional[str], archived: bool) -> tuple:
        with self._lock:
            items = [c for c in self.conversations.values() if (c["archived_at"] is not None) == archived]
            if search:
                s = search.lower()
                items = [c for c in items if s in c["title"].lower() or any(
                    m["role"] == "user" and m["conversation_id"] == c["id"] and s in m["text"].lower() for m in self.messages.values())]
            items.sort(key=lambda c: (c["last_message_at"], c["id"]), reverse=True)
            if cursor:
                ts, cid = decode_cursor(cursor)
                items = [c for c in items if (c["last_message_at"], c["id"]) < (ts, cid)]
            page = items[: limit + 1]
            nxt = encode_cursor(page[limit - 1]["last_message_at"], page[limit - 1]["id"]) if len(page) > limit else None
            return copy.deepcopy(page[:limit]), nxt

    def update_conversation(self, conv_id: str, title: Optional[str], archived: Optional[bool]) -> Optional[dict]:
        with self._lock:
            c = self.conversations.get(conv_id)
            if not c:
                return None
            if title is not None:
                c["title"], c["title_source"] = title.strip(), "manual"
            if archived is not None:
                c["archived_at"] = _now() if archived else None
            c["updated_at"] = _now()
            return copy.deepcopy(c)

    def delete_conversation(self, conv_id: str) -> str:
        with self._lock:
            if conv_id not in self.conversations:
                return "not_found"
            if any(r["conversation_id"] == conv_id and r["status"] == "running" for r in self.runs.values()):
                return "active"
            del self.conversations[conv_id]
            for k in [k for k, m in self.messages.items() if m["conversation_id"] == conv_id]:
                del self.messages[k]
            for k in [k for k, r in self.runs.items() if r["conversation_id"] == conv_id]:
                del self.runs[k]
            return "deleted"

    # ------------------------------------------------------------ messages
    def _run_for(self, message_id: str) -> Optional[str]:
        for r in self.runs.values():
            if message_id in (r["user_message_id"], r["assistant_message_id"]):
                return r["id"]
        return None

    def list_messages(self, conv_id: str, after: int, limit: int) -> list:
        with self._lock:
            ms = sorted((m for m in self.messages.values() if m["conversation_id"] == conv_id and m["sequence"] > after),
                        key=lambda m: m["sequence"])[:limit]
            return [{**copy.deepcopy(m), "run_id": self._run_for(m["id"])} for m in ms]

    def get_message(self, message_id: str) -> Optional[dict]:
        with self._lock:
            m = self.messages.get(message_id)
            return {**copy.deepcopy(m), "run_id": self._run_for(message_id)} if m else None

    def recent_turns(self, conv_id: str, n: int) -> list:
        with self._lock:
            ms = sorted((m for m in self.messages.values() if m["conversation_id"] == conv_id), key=lambda m: m["sequence"])
            turns = []
            for u, a in zip(ms[0::2], ms[1::2]):
                if u["role"] == "user" and a["role"] == "assistant" and a["status"] == "complete" and a["response"]:
                    turns.append((u["text"], copy.deepcopy(a["response"])))
            return turns[-n:]

    # ------------------------------------------------------------ runs
    def _interrupt_stale_locked(self, stale_s: int, conv_id: Optional[str] = None) -> int:
        cutoff, n = _now() - timedelta(seconds=stale_s), 0
        for r in self.runs.values():
            if r["status"] == "running" and r["heartbeat_at"] <= cutoff and (conv_id is None or r["conversation_id"] == conv_id):
                self._finish_locked(r, "interrupted", "", None, "interrupted", "interrupted", None)
                n += 1
        return n

    def _finish_locked(self, r: dict, status, text, response, msg_status, error_code, usage) -> None:
        r.update(status=status, finished_at=_now(), error_code=error_code, usage=usage)
        m = self.messages[r["assistant_message_id"]]
        m.update(text=text, response=copy.deepcopy(response), status=msg_status)
        c = self.conversations.get(r["conversation_id"])
        if c:
            c["last_message_at"] = c["updated_at"] = _now()

    def start_run(self, conv_id: str, text: str, key: str, request_hash: str, title: str, stale_s: int) -> StartResult:
        with self._lock:
            c = self.conversations.get(conv_id)
            if not c:
                return StartResult("not_found")
            self._interrupt_stale_locked(stale_s, conv_id)
            for r in self.runs.values():
                if r["conversation_id"] == conv_id and r["idempotency_key"] == key:
                    return StartResult("existing" if r["request_hash"] == request_hash else "key_mismatch", copy.deepcopy(r))
            active = next((r for r in self.runs.values() if r["conversation_id"] == conv_id and r["status"] == "running"), None)
            if active:
                return StartResult("busy", copy.deepcopy(active))
            seq = max((m["sequence"] for m in self.messages.values() if m["conversation_id"] == conv_id), default=0)
            now = _now()
            um = {"id": str(uuid.uuid4()), "conversation_id": conv_id, "sequence": seq + 1, "role": "user", "text": text, "response": None,
                  "status": "complete", "created_at": now}
            am = {"id": str(uuid.uuid4()), "conversation_id": conv_id, "sequence": seq + 2, "role": "assistant", "text": "", "response": None,
                  "status": "pending", "created_at": now}
            self.messages[um["id"]], self.messages[am["id"]] = um, am
            run = {"id": str(uuid.uuid4()), "conversation_id": conv_id, "user_message_id": um["id"], "assistant_message_id": am["id"],
                   "idempotency_key": key, "request_hash": request_hash, "status": "running", "cancel_requested": False,
                   "created_at": now, "started_at": now, "heartbeat_at": now, "finished_at": None, "error_code": None, "usage": None}
            self.runs[run["id"]] = run
            if seq == 0 and c["title_source"] == "auto":
                c["title"] = title
            c["last_message_at"] = c["updated_at"] = now
            return StartResult("new", copy.deepcopy(run))

    def get_run(self, run_id: str) -> Optional[dict]:
        with self._lock:
            r = self.runs.get(run_id)
            return copy.deepcopy(r) if r else None

    def heartbeat(self, run_id: str) -> None:
        with self._lock:
            r = self.runs.get(run_id)
            if r and r["status"] == "running":
                r["heartbeat_at"] = _now()

    def request_cancel(self, run_id: str) -> Optional[dict]:
        with self._lock:
            r = self.runs.get(run_id)
            if r and r["status"] == "running":
                r["cancel_requested"] = True
            return copy.deepcopy(r) if r else None

    def cancel_requested(self, run_id: str) -> bool:
        with self._lock:
            r = self.runs.get(run_id)
            return bool(r and r["cancel_requested"])

    def finish_run(self, run_id: str, status: str, text: str, response: Optional[dict], msg_status: str,
                   error_code: Optional[str], usage: Optional[dict]) -> bool:
        if response is not None and len(json.dumps(response, default=str)) > MAX_RESPONSE_BYTES:
            raise ValueError("response_too_large")
        with self._lock:
            r = self.runs.get(run_id)
            if not r or r["status"] != "running":
                return False  # already cancelled/interrupted/finished: never overwrite a terminal state
            self._finish_locked(r, status, text, response, msg_status, error_code, usage)
            return True

    def interrupt_stale(self, stale_s: int) -> int:
        with self._lock:
            return self._interrupt_stale_locked(stale_s)

    def ping(self) -> bool:
        return True
