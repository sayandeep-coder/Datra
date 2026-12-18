"""PostgreSQL ChatRepository over the dedicated application schema (migration 009). All SQL is parameterized; the schema
name is validated as an identifier. Errors are converted to RepositoryError (no SQL/params/URLs leak). start_run and
finish_run are single transactions; the one-active-run rule is also enforced by a partial unique index."""
from __future__ import annotations

import json
import re
from typing import Callable, Optional

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from backend.db.pool import BoundedPool, PoolExhausted
from .base import MAX_RESPONSE_BYTES, RepositoryError, StartResult, decode_cursor, encode_cursor

_IDENT = re.compile(r"^[a-z_][a-z0-9_]{0,40}$")
_CONV = "id, title, title_source, created_at, updated_at, last_message_at, archived_at"
_RUN = ("id, conversation_id, user_message_id, assistant_message_id, idempotency_key, request_hash, status, cancel_requested, "
        "created_at, started_at, heartbeat_at, finished_at, error_code, usage")


def _like(s: str) -> str:
    return "%" + s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _clean(row: Optional[dict]) -> Optional[dict]:
    if row is None:
        return None
    return {k: (str(v) if k.endswith("id") or k == "idempotency_key" else v) for k, v in row.items()}


class PostgresChatRepository:
    def __init__(self, connect: Callable, schema: str = "datra_app", pool_size: int = 5):
        if not _IDENT.match(schema):
            raise ValueError("invalid schema name")
        self.s = schema
        self.pool = BoundedPool(lambda: _connect_autocommit(connect), pool_size)

    # ------------------------------------------------------------ plumbing
    def _run(self, fn):
        for attempt in (0, 1):
            try:
                with self.pool.connection() as conn:
                    return fn(conn)
            except psycopg.OperationalError:
                if attempt == 1:
                    raise RepositoryError("db_unavailable") from None
            except PoolExhausted:
                raise RepositoryError("db_busy") from None
            except RepositoryError:
                raise
            except psycopg.Error:
                raise RepositoryError("db_error") from None

    # ------------------------------------------------------------ conversations
    def create_conversation(self, title: str, title_source: str = "auto") -> dict:
        def f(conn):
            return _clean(conn.execute(f"INSERT INTO {self.s}.conversations (title, title_source) VALUES (%s, %s) RETURNING {_CONV}",
                                       (title, title_source)).fetchone())
        return self._run(f)

    def get_conversation(self, conv_id: str) -> Optional[dict]:
        return self._run(lambda c: _clean(c.execute(f"SELECT {_CONV} FROM {self.s}.conversations WHERE id = %s", (conv_id,)).fetchone()))

    def list_conversations(self, limit: int, cursor: Optional[str], search: Optional[str], archived: bool) -> tuple:
        where, params = ["archived_at IS NOT NULL" if archived else "archived_at IS NULL"], []
        if cursor:
            ts, cid = decode_cursor(cursor)
            where.append("(last_message_at, id) < (%s::timestamptz, %s::uuid)")
            params += [ts, cid]
        if search:
            where.append(f"(title ILIKE %s OR EXISTS (SELECT 1 FROM {self.s}.messages m WHERE m.conversation_id = conversations.id "
                         f"AND m.role = 'user' AND m.text ILIKE %s))")
            params += [_like(search), _like(search)]
        sql = f"SELECT {_CONV} FROM {self.s}.conversations WHERE {' AND '.join(where)} ORDER BY last_message_at DESC, id DESC LIMIT %s"
        rows = self._run(lambda c: c.execute(sql, params + [limit + 1]).fetchall())
        rows = [_clean(r) for r in rows]
        nxt = encode_cursor(rows[limit - 1]["last_message_at"], rows[limit - 1]["id"]) if len(rows) > limit else None
        return rows[:limit], nxt

    def update_conversation(self, conv_id: str, title: Optional[str], archived: Optional[bool]) -> Optional[dict]:
        def f(conn):
            sets, params = ["updated_at = now()"], []
            if title is not None:
                sets += ["title = %s", "title_source = 'manual'"]
                params.append(title.strip())
            if archived is not None:
                sets.append("archived_at = now()" if archived else "archived_at = NULL")
            return _clean(conn.execute(f"UPDATE {self.s}.conversations SET {', '.join(sets)} WHERE id = %s RETURNING {_CONV}",
                                       params + [conv_id]).fetchone())
        return self._run(f)

    def delete_conversation(self, conv_id: str) -> str:
        def f(conn):
            with conn.transaction():
                row = conn.execute(f"SELECT id FROM {self.s}.conversations WHERE id = %s FOR UPDATE", (conv_id,)).fetchone()
                if not row:
                    return "not_found"
                if conn.execute(f"SELECT 1 FROM {self.s}.runs WHERE conversation_id = %s AND status = 'running'", (conv_id,)).fetchone():
                    return "active"
                conn.execute(f"DELETE FROM {self.s}.conversations WHERE id = %s", (conv_id,))  # messages/runs cascade
                return "deleted"
        return self._run(f)

    # ------------------------------------------------------------ messages
    def list_messages(self, conv_id: str, after: int, limit: int) -> list:
        sql = (f"SELECT m.id, m.conversation_id, m.sequence, m.role, m.text, m.response, m.status, m.created_at, r.id AS run_id "
               f"FROM {self.s}.messages m LEFT JOIN {self.s}.runs r ON r.user_message_id = m.id OR r.assistant_message_id = m.id "
               f"WHERE m.conversation_id = %s AND m.sequence > %s ORDER BY m.sequence LIMIT %s")
        return [_clean(r) for r in self._run(lambda c: c.execute(sql, (conv_id, after, limit)).fetchall())]

    def get_message(self, message_id: str) -> Optional[dict]:
        sql = (f"SELECT m.id, m.conversation_id, m.sequence, m.role, m.text, m.response, m.status, m.created_at, r.id AS run_id "
               f"FROM {self.s}.messages m LEFT JOIN {self.s}.runs r ON r.user_message_id = m.id OR r.assistant_message_id = m.id WHERE m.id = %s")
        return self._run(lambda c: _clean(c.execute(sql, (message_id,)).fetchone()))

    def recent_turns(self, conv_id: str, n: int) -> list:
        sql = (f"SELECT u.text AS q, a.response AS r FROM {self.s}.messages u JOIN {self.s}.messages a "
               f"ON a.conversation_id = u.conversation_id AND a.sequence = u.sequence + 1 "
               f"WHERE u.conversation_id = %s AND u.role = 'user' AND a.role = 'assistant' AND a.status = 'complete' AND a.response IS NOT NULL "
               f"ORDER BY u.sequence DESC LIMIT %s")
        rows = self._run(lambda c: c.execute(sql, (conv_id, n)).fetchall())
        return [(r["q"], r["r"]) for r in reversed(rows)]

    # ------------------------------------------------------------ runs
    def _interrupt_stale(self, conn, stale_s: int, conv_id: Optional[str] = None) -> int:
        cond, params = "status = 'running' AND heartbeat_at < now() - make_interval(secs => %s)", [stale_s]
        if conv_id:
            cond, params = cond + " AND conversation_id = %s", params + [conv_id]
        rows = conn.execute(f"UPDATE {self.s}.runs SET status = 'interrupted', finished_at = now(), error_code = 'interrupted' "
                            f"WHERE {cond} RETURNING assistant_message_id, conversation_id", params).fetchall()
        for r in rows:
            conn.execute(f"UPDATE {self.s}.messages SET status = 'interrupted' WHERE id = %s", (r["assistant_message_id"],))
            conn.execute(f"UPDATE {self.s}.conversations SET last_message_at = now(), updated_at = now() WHERE id = %s", (r["conversation_id"],))
        return len(rows)

    def start_run(self, conv_id: str, text: str, key: str, request_hash: str, title: str, stale_s: int) -> StartResult:
        def f(conn):
            with conn.transaction():
                conv = conn.execute(f"SELECT id, title_source FROM {self.s}.conversations WHERE id = %s FOR UPDATE", (conv_id,)).fetchone()
                if not conv:
                    return StartResult("not_found")
                self._interrupt_stale(conn, stale_s, conv_id)
                ex = conn.execute(f"SELECT {_RUN} FROM {self.s}.runs WHERE conversation_id = %s AND idempotency_key = %s", (conv_id, key)).fetchone()
                if ex:
                    return StartResult("existing" if ex["request_hash"] == request_hash else "key_mismatch", _clean(ex))
                act = conn.execute(f"SELECT {_RUN} FROM {self.s}.runs WHERE conversation_id = %s AND status = 'running'", (conv_id,)).fetchone()
                if act:
                    return StartResult("busy", _clean(act))
                seq = conn.execute(f"SELECT COALESCE(MAX(sequence), 0) AS s FROM {self.s}.messages WHERE conversation_id = %s", (conv_id,)).fetchone()["s"]
                um = conn.execute(f"INSERT INTO {self.s}.messages (conversation_id, sequence, role, text, status) VALUES (%s, %s, 'user', %s, 'complete') RETURNING id",
                                  (conv_id, seq + 1, text)).fetchone()["id"]
                am = conn.execute(f"INSERT INTO {self.s}.messages (conversation_id, sequence, role, text, status) VALUES (%s, %s, 'assistant', '', 'pending') RETURNING id",
                                  (conv_id, seq + 2)).fetchone()["id"]
                run = conn.execute(f"INSERT INTO {self.s}.runs (conversation_id, user_message_id, assistant_message_id, idempotency_key, request_hash) "
                                   f"VALUES (%s, %s, %s, %s, %s) RETURNING {_RUN}", (conv_id, um, am, key, request_hash)).fetchone()
                if seq == 0 and conv["title_source"] == "auto":
                    conn.execute(f"UPDATE {self.s}.conversations SET title = %s, last_message_at = now(), updated_at = now() WHERE id = %s", (title, conv_id))
                else:
                    conn.execute(f"UPDATE {self.s}.conversations SET last_message_at = now(), updated_at = now() WHERE id = %s", (conv_id,))
                return StartResult("new", _clean(run))
        try:
            return self._run(f)
        except RepositoryError:
            raise

    def get_run(self, run_id: str) -> Optional[dict]:
        return self._run(lambda c: _clean(c.execute(f"SELECT {_RUN} FROM {self.s}.runs WHERE id = %s", (run_id,)).fetchone()))

    def heartbeat(self, run_id: str) -> None:
        self._run(lambda c: c.execute(f"UPDATE {self.s}.runs SET heartbeat_at = now() WHERE id = %s AND status = 'running'", (run_id,)))

    def request_cancel(self, run_id: str) -> Optional[dict]:
        def f(conn):
            conn.execute(f"UPDATE {self.s}.runs SET cancel_requested = true WHERE id = %s AND status = 'running'", (run_id,))
            return _clean(conn.execute(f"SELECT {_RUN} FROM {self.s}.runs WHERE id = %s", (run_id,)).fetchone())
        return self._run(f)

    def cancel_requested(self, run_id: str) -> bool:
        row = self._run(lambda c: c.execute(f"SELECT cancel_requested FROM {self.s}.runs WHERE id = %s", (run_id,)).fetchone())
        return bool(row and row["cancel_requested"])

    def finish_run(self, run_id: str, status: str, text: str, response: Optional[dict], msg_status: str,
                   error_code: Optional[str], usage: Optional[dict]) -> bool:
        if response is not None and len(json.dumps(response, default=str)) > MAX_RESPONSE_BYTES:
            raise ValueError("response_too_large")

        def f(conn):
            with conn.transaction():
                row = conn.execute(f"UPDATE {self.s}.runs SET status = %s, finished_at = now(), error_code = %s, usage = %s "
                                   f"WHERE id = %s AND status = 'running' RETURNING assistant_message_id, conversation_id",
                                   (status, error_code, Jsonb(usage) if usage is not None else None, run_id)).fetchone()
                if not row:
                    return False  # already terminal (cancelled/interrupted): never overwritten
                conn.execute(f"UPDATE {self.s}.messages SET text = %s, response = %s, status = %s WHERE id = %s",
                             (text[:20000], Jsonb(response) if response is not None else None, msg_status, row["assistant_message_id"]))
                conn.execute(f"UPDATE {self.s}.conversations SET last_message_at = now(), updated_at = now() WHERE id = %s", (row["conversation_id"],))
                return True
        return self._run(f)

    def interrupt_stale(self, stale_s: int) -> int:
        def f(conn):
            with conn.transaction():
                return self._interrupt_stale(conn, stale_s)
        return self._run(f)

    def ping(self) -> bool:
        return bool(self._run(lambda c: c.execute("SELECT 1 AS ok").fetchone()))


def _connect_autocommit(connect: Callable):
    conn = connect()
    conn.autocommit = True
    conn.row_factory = dict_row
    return conn
