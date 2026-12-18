"""Datra terminal client. Default = LIVE: Claude Haiku 5.5 (Anthropic API, key from your .env) + your Neon DB.

  python -m cli                       # interactive chat (live)
  python -m cli "your question"       # one-shot (live)
  python -m cli --selftest            # run the sample questions across all pipelines and report PASS/FAIL
  python -m cli --offline             # no API/DB: keyword stand-in model on local data (harness only)

In chat: /help /samples /run N /json /trace /stream /new /status /quit
"""
from __future__ import annotations

import argparse
import json
import sys
import time

from cli import render
from cli.samples import SAMPLES
from database.connection import safe_error


# ------------------------------------------------------------------ agent construction
def preflight_live() -> dict:
    """Redacted checks: what is ready for the pipelines. Returns {'sql': bool, 'rag': bool, 'notes': [...]}."""
    from database.connection import get_connection

    notes, sql_ok, rag_ok = [], False, False
    try:
        with get_connection(env_var="DATABASE_URL") as conn, conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM information_schema.views WHERE table_schema='datra' AND table_name LIKE 'v\\_ai\\_%'")
            n_views = cur.fetchone()[0]
            sql_ok = n_views >= 6
            if not sql_ok:
                notes.append(f"AI views missing ({n_views}/6): apply migration 006 ->  python -m scripts.migrate --apply")
            cur.execute("SELECT to_regclass('datra.knowledge_chunks') IS NOT NULL")
            if cur.fetchone()[0]:
                cur.execute("SELECT count(*) FROM datra.knowledge_chunks")
                n = cur.fetchone()[0]
                rag_ok = n > 0
                if not rag_ok:
                    notes.append("knowledge index is empty: run  python -m scripts.index_knowledge --source db")
            else:
                notes.append("knowledge tables missing: apply migration 007 ->  python -m scripts.migrate --apply")
    except Exception as exc:
        notes.append(f"database not reachable: {safe_error(exc)}")
    return {"sql": sql_ok, "rag": rag_ok, "notes": notes}


def build_live_agent(no_rag: bool):
    from intelligence.graph import DatraAgent
    from intelligence.llm import AnthropicMessagesClient, LLMError
    from intelligence.settings import Budget, load_model_config
    from intelligence.sql_executor import PgQueryRunner
    from database.connection import get_connection

    try:
        llm = AnthropicMessagesClient(load_model_config())
    except LLMError as exc:
        hint = {"missing_api_key": "ANTHROPIC_API_KEY is not set in your .env", "engine_disabled": "set \"enabled\": true in config/ai_engine.json"}
        raise SystemExit(f"Cannot start the AI engine: {hint.get(exc.category, exc.category)}")
    status = preflight_live()
    for n in status["notes"]:
        print(render.c(f"  ! {n}", "yellow"))
    if not status["sql"]:
        raise SystemExit("SQL pipeline is not ready (see above). Fix that first.")
    budget = Budget()
    runner = PgQueryRunner(lambda: get_connection(env_var="DATABASE_URL"), budget)
    retriever = None
    if not no_rag and status["rag"]:
        try:
            from intelligence.rag.embeddings import embedder_for
            from intelligence.rag.retrieval import Retriever
            from intelligence.rag.vector_store import PgVectorStore
            from scripts.index_knowledge import stored_model_name

            emb, _ = embedder_for(stored_model_name())
            retriever = Retriever(emb, PgVectorStore(lambda: get_connection(env_var="DATABASE_URL")), budget.retrieval_top_k)
        except Exception as exc:
            print(render.c(f"  ! document search disabled: {safe_error(exc)}  ", "yellow"))
    elif not no_rag:
        print(render.c("  ! document search (RAG) is off until the index exists; SQL questions work.", "yellow"))
    return DatraAgent(llm, runner, retriever, budget), {"mode": "live", "model": "claude-haiku-5-5 (effort medium)", "rag": retriever is not None}


def build_agent(args):
    if args.offline:
        from cli.offline import build_offline_agent

        return build_offline_agent(lambda m: print(render.c(f"  {m}", "dim"))), {"mode": "offline (stand-in model, no API)", "model": "heuristic", "rag": True}
    return build_live_agent(args.no_rag)


# ------------------------------------------------------------------ running one question with streaming
def run_question(agent, q: str, session: str | None, stream: bool, trace: bool, as_json: bool):
    t0 = time.perf_counter()
    final = None
    last = t0
    for ev in agent.stream(q, session):
        if ev["type"] == "node":
            now = time.perf_counter()
            if trace:
                render.node_line(ev["node"], ev["info"], int((now - last) * 1000), ev["calls"])
            last = now
        else:
            final = ev["envelope"]
    if as_json:
        print(final.model_dump_json(indent=2))
    else:
        render.envelope(final, stream=stream)
    print(render.c(f"  total {int((time.perf_counter() - t0) * 1000)} ms", "dim"))
    return final


def selftest(agent, trace: bool) -> int:
    print(render.c("Running sample questions through the full pipeline ...", "bold"))
    sid, results = None, []
    for i, (cat, q, expect) in enumerate(SAMPLES, 1):
        if cat != "followup":
            sid = None  # follow-ups share one session; everything else is isolated
        print(render.c(f"\n[{i}/{len(SAMPLES)}] ({cat}) {q}", "bold"))
        env = run_question(agent, q, sid, stream=False, trace=trace, as_json=False)
        sid = env.context.session_id if env.context else sid
        results.append((cat, q, expect, env.status))
    print(render.c("\nSummary", "bold"))
    bad = 0
    for i, (cat, q, expect, got) in enumerate(results, 1):
        ok = expect == got
        bad += not ok
        print(f"  {render.c('PASS' if ok else 'FAIL', 'green' if ok else 'red')} {i:>2} {cat:<13} expected={expect:<13} got={got:<13} {q[:60]}")
    print(f"\n{len(results) - bad}/{len(results)} as expected")
    return 0 if not bad else 2


HELP = """commands:
  /samples        list sample questions        /run N   run sample N
  /trace          toggle pipeline-step lines   /stream  toggle streamed answer
  /json           toggle raw JSON envelope     /new     start a fresh session (clears memory)
  /status         show mode, session, toggles  /quit    exit
anything else is asked as a question (follow-ups like "and what about October?" use session memory)."""


def chat(agent, info: dict, args) -> int:
    state = {"session": None, "trace": not args.no_trace, "stream": not args.no_stream, "json": args.json}
    print(render.c(f"Datra CLI - {info['mode']} | model: {info['model']} | document search: {'on' if info['rag'] else 'off'}", "bold"))
    print("Ask about orders, delivery, ratings, revenue, marketing, or customer feedback. /help for commands.")
    while True:
        try:
            line = input(render.c("\nyou> ", "cyan", "bold")).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not line:
            continue
        if line.startswith("/"):
            cmd, _, rest = line.partition(" ")
            if cmd in ("/quit", "/exit", "/q"):
                return 0
            elif cmd == "/help":
                print(HELP)
            elif cmd == "/samples":
                for i, (cat, q, _) in enumerate(SAMPLES, 1):
                    print(f"  {i:>2}. ({cat}) {q}")
            elif cmd == "/run":
                try:
                    cat, q, _ = SAMPLES[int(rest) - 1]
                except (ValueError, IndexError):
                    print("usage: /run N (see /samples)")
                    continue
                print(render.c(f"you> {q}", "dim"))
                env = run_question(agent, q, state["session"], state["stream"], state["trace"], state["json"])
                state["session"] = env.context.session_id
            elif cmd in ("/trace", "/stream", "/json"):
                k = cmd[1:]
                state[k] = not state[k]
                print(f"{k}: {'on' if state[k] else 'off'}")
            elif cmd == "/new":
                if state["session"]:
                    agent.reset_session(state["session"])
                state["session"] = None
                print("new session started")
            elif cmd == "/status":
                print(f"mode={info['mode']} model={info['model']} rag={info['rag']} session={state['session'] or '(new)'} "
                      f"trace={state['trace']} stream={state['stream']} json={state['json']}")
            else:
                print("unknown command, try /help")
            continue
        try:
            env = run_question(agent, line, state["session"], state["stream"], state["trace"], state["json"])
            state["session"] = env.context.session_id
        except KeyboardInterrupt:
            print("\n(cancelled)")
        except Exception as exc:  # never leak internals or secrets
            print(render.c(f"error: {safe_error(exc)}", "red"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m cli", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("question", nargs="?", help="ask one question and exit")
    ap.add_argument("--offline", action="store_true", help="no Anthropic/DB: stand-in model on local processed data")
    ap.add_argument("--no-rag", action="store_true", help="skip document search")
    ap.add_argument("--selftest", action="store_true", help="run the sample questions and report PASS/FAIL")
    ap.add_argument("--json", action="store_true", help="print the full response envelope as JSON")
    ap.add_argument("--no-stream", action="store_true", help="print the answer at once instead of streaming")
    ap.add_argument("--no-trace", action="store_true", help="hide pipeline-step progress lines")
    ap.add_argument("--no-color", action="store_true")
    args = ap.parse_args(argv)
    render.init(not args.no_color)
    agent, info = build_agent(args)
    if args.selftest:
        return selftest(agent, trace=not args.no_trace)
    if args.question:
        run_question(agent, args.question, None, not args.no_stream, not args.no_trace, args.json)
        return 0
    return chat(agent, info, args)


if __name__ == "__main__":
    raise SystemExit(main())
