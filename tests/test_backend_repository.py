"""Repository contract: the same behavioural tests run against the in-memory repository (always) and PostgreSQL (opt-in).

Owner-run PostgreSQL variant:  $env:DATRA_TEST_PG_URL = "<dev branch url>" ; python -m pytest tests/test_backend_repository.py
It creates a THROWAWAY schema named datra_app_test_<random> from migration 009, and drops only that schema afterwards.
"""
import os
import re
import threading
import uuid
from pathlib import Path

import pytest

from backend.repositories.base import StartResult, decode_cursor, derive_title, encode_cursor
from backend.repositories.memory import InMemoryChatRepository

MIGRATION = Path(__file__).resolve().parent.parent / "database" / "migrations" / "009_app_chat.sql"


@pytest.fixture(params=["memory", "postgres"])
def repo(request):
    if request.param == "memory":
        yield InMemoryChatRepository()
        return
    url = os.getenv("DATRA_TEST_PG_URL")
    if not url:
        pytest.skip("set DATRA_TEST_PG_URL (dev branch) to run the PostgreSQL contract tests")
    import psycopg

    from backend.repositories.postgres import PostgresChatRepository

    schema = "datra_app_test_" + uuid.uuid4().hex[:8]
    assert schema.startswith("datra_app_test_")  # guard: only ever touches its own throwaway schema
    with psycopg.connect(url, autocommit=True) as c:
        c.execute(MIGRATION.read_text(encoding="utf-8").replace("datra_app", schema))
    r = PostgresChatRepository(lambda: psycopg.connect(url), schema, 6)
    yield r
    r.pool.close()
    with psycopg.connect(url, autocommit=True) as c:
        c.execute(f"DROP SCHEMA {schema} CASCADE")


def new_run(repo, cid, text="q", key=None, stale=60):
    return repo.start_run(cid, text, key or str(uuid.uuid4()), "h-" + text, derive_title(text), stale)


def test_conversation_crud_and_manual_title_flag(repo):
    c = repo.create_conversation("New chat")
    assert repo.get_conversation(c["id"])["title"] == "New chat" and c["archived_at"] is None
    u = repo.update_conversation(c["id"], "Renamed", None)
    assert u["title"] == "Renamed" and u["title_source"] == "manual"
    assert repo.update_conversation(c["id"], None, True)["archived_at"] is not None
    assert repo.update_conversation(c["id"], None, False)["archived_at"] is None
    assert repo.update_conversation(str(uuid.uuid4()), "x", None) is None and repo.get_conversation(str(uuid.uuid4())) is None


def test_listing_is_ordered_by_activity_with_a_stable_cursor(repo):
    ids = [repo.create_conversation(f"c{i}")["id"] for i in range(5)]
    new_run(repo, ids[1])  # activity on c1
    page, cur = repo.list_conversations(2, None, None, False)
    assert page[0]["id"] == ids[1] and cur
    seen = [c["id"] for c in page]
    while cur:
        page, cur = repo.list_conversations(2, cur, None, False)
        seen += [c["id"] for c in page]
    assert len(seen) == 5 and len(set(seen)) == 5
    assert repo.list_conversations(10, None, "c3", False)[0][0]["id"] == ids[3]
    assert repo.list_conversations(10, None, "100%_x", False)[0] == []  # LIKE wildcards are escaped, not interpreted
    assert repo.list_conversations(10, None, None, True)[0] == []


def test_start_run_is_atomic_orders_messages_and_titles_the_first_question(repo):
    c = repo.create_conversation("New chat")
    res = new_run(repo, c["id"], "What was the average delivery time?")
    assert isinstance(res, StartResult) and res.kind == "new" and res.run["status"] == "running"
    msgs = repo.list_messages(c["id"], 0, 10)
    assert [(m["sequence"], m["role"], m["status"]) for m in msgs] == [(1, "user", "complete"), (2, "assistant", "pending")]
    assert msgs[1]["id"] == res.run["assistant_message_id"] and msgs[0]["run_id"] == res.run["id"]
    assert repo.get_conversation(c["id"])["title"] == "What was the average delivery time?"
    assert new_run(repo, str(uuid.uuid4())).kind == "not_found"


def test_one_active_run_per_conversation_and_idempotency_keys(repo):
    c = repo.create_conversation("t")
    key = str(uuid.uuid4())
    first = new_run(repo, c["id"], "one", key)
    assert new_run(repo, c["id"], "two").kind == "busy"
    again = repo.start_run(c["id"], "one", key, "h-one", "one", 60)
    assert again.kind == "existing" and again.run["id"] == first.run["id"]
    assert repo.start_run(c["id"], "different", key, "h-different", "d", 60).kind == "key_mismatch"
    assert len(repo.list_messages(c["id"], 0, 10)) == 2  # the refused attempts stored nothing


def test_finish_run_is_atomic_single_shot_and_never_overwrites_a_terminal_state(repo):
    c = repo.create_conversation("t")
    run = new_run(repo, c["id"], "q").run
    env = {"status": "ok", "answer": "A", "charts": [{"kind": "kpi"}]}
    assert repo.finish_run(run["id"], "completed", "A", env, "complete", None, {"llm_calls": 3}) is True
    r = repo.get_run(run["id"])
    assert r["status"] == "completed" and r["finished_at"] is not None and r["usage"] == {"llm_calls": 3}
    m = repo.get_message(run["assistant_message_id"])
    assert m["status"] == "complete" and m["text"] == "A" and m["response"] == env
    assert repo.finish_run(run["id"], "failed", "late", None, "failed", "x", None) is False
    assert repo.get_message(run["assistant_message_id"])["response"] == env
    assert new_run(repo, c["id"], "next").kind == "new"  # lock released after completion


def test_cancel_flag_and_cancelled_state(repo):
    c = repo.create_conversation("t")
    run = new_run(repo, c["id"]).run
    assert repo.cancel_requested(run["id"]) is False
    assert repo.request_cancel(run["id"])["cancel_requested"] is True and repo.cancel_requested(run["id"]) is True
    assert repo.finish_run(run["id"], "cancelled", "", None, "cancelled", "cancelled", None)
    assert repo.get_message(run["assistant_message_id"])["status"] == "cancelled"
    assert repo.request_cancel(str(uuid.uuid4())) is None


def test_interrupt_stale_marks_run_and_message(repo):
    c = repo.create_conversation("t")
    run = new_run(repo, c["id"]).run
    repo.heartbeat(run["id"])
    assert repo.interrupt_stale(3600) == 0  # fresh heartbeat
    assert repo.interrupt_stale(0) == 1
    assert repo.get_run(run["id"])["status"] == "interrupted" and repo.get_message(run["assistant_message_id"])["status"] == "interrupted"
    assert new_run(repo, c["id"]).kind == "new"


def test_delete_cascades_but_is_refused_while_a_run_is_active(repo):
    c = repo.create_conversation("t")
    run = new_run(repo, c["id"]).run
    assert repo.delete_conversation(c["id"]) == "active"
    repo.finish_run(run["id"], "completed", "a", {"status": "ok"}, "complete", None, None)
    assert repo.delete_conversation(c["id"]) == "deleted"
    assert repo.get_run(run["id"]) is None and repo.get_message(run["assistant_message_id"]) is None and repo.get_conversation(c["id"]) is None
    assert repo.delete_conversation(c["id"]) == "not_found"


def test_recent_turns_include_only_completed_answers_oldest_first(repo):
    c = repo.create_conversation("t")
    for i, status in enumerate(["completed", "failed", "completed"]):
        run = new_run(repo, c["id"], f"q{i}").run
        ok = status == "completed"
        repo.finish_run(run["id"], status, f"a{i}", {"status": "ok" if ok else "error", "n": i}, "complete" if ok else "failed", None if ok else "e", None)
    turns = repo.recent_turns(c["id"], 4)
    assert [q for q, _ in turns] == ["q0", "q2"] and [r["n"] for _, r in turns] == [0, 2]
    assert [q for q, _ in repo.recent_turns(c["id"], 1)] == ["q2"]


def test_concurrent_starts_in_one_conversation_yield_exactly_one_run(repo):
    c = repo.create_conversation("t")
    results, barrier = [], threading.Barrier(8)

    def go(i):
        barrier.wait()
        results.append(new_run(repo, c["id"], f"q{i}").kind)

    ts = [threading.Thread(target=go, args=(i,)) for i in range(8)]
    [t.start() for t in ts]
    [t.join(20) for t in ts]
    assert sorted(results) == ["busy"] * 7 + ["new"]
    assert [m["sequence"] for m in repo.list_messages(c["id"], 0, 10)] == [1, 2]  # no duplicate / skipped sequence numbers


def test_oversized_responses_are_refused(repo):
    c = repo.create_conversation("t")
    run = new_run(repo, c["id"]).run
    with pytest.raises(ValueError):
        repo.finish_run(run["id"], "completed", "a", {"blob": "x" * 500_000}, "complete", None, None)
    assert repo.get_run(run["id"])["status"] == "running"


# ------------------------------------------------------------------ helpers and the reviewed migration
def test_cursor_round_trip_and_rejects_garbage():
    from datetime import datetime, timezone

    ts = datetime.now(timezone.utc)
    assert decode_cursor(encode_cursor(ts, "abc")) == (ts, "abc")
    for bad in ("", "!!!", "e30", "WyJub3QtYS1kYXRlIiwgInglIl0"):
        with pytest.raises(ValueError):
            decode_cursor(bad)


def test_derive_title_is_deterministic_short_and_word_aligned():
    assert derive_title("  hello   world ") == "hello world"
    t = derive_title("word " * 40)
    assert len(t) <= 61 and t.endswith("…") and derive_title("word " * 40) == t and derive_title("") == "New chat"


def test_migration_009_is_additive_and_matches_what_the_repository_uses():
    sql = MIGRATION.read_text(encoding="utf-8")
    from database.migrate import forbidden_statements, list_migrations

    assert forbidden_statements(sql) == [] and "009_app_chat.sql" in [m[0] for m in list_migrations()]
    low = re.sub(r"--[^\n]*", "", sql.lower())  # code only, not comments
    assert "unique (conversation_id, sequence)" in low and "unique (conversation_id, idempotency_key)" in low
    assert "uq_runs_one_active" in low and "where status = 'running'" in low  # DB-enforced single active run
    assert "on delete cascade" in low and "timestamptz" in low and low.count("references datra_app.") >= 3
    assert "users" not in low and "tenant" not in low  # single admin: no multi-user tables
    src = (MIGRATION.parent.parent.parent / "backend" / "repositories" / "postgres.py").read_text(encoding="utf-8")
    for col in re.findall(r"[a-z_]+", re.search(r'_RUN = \((.*?)\)\n', src, re.S).group(1).replace('"', " ")):
        if col not in {"id"}:
            assert col in low, col
    for col in ("title_source", "last_message_at", "archived_at", "response", "sequence", "heartbeat_at", "cancel_requested", "request_hash"):
        assert col in low
