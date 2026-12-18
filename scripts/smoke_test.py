"""Owner-run, budget-limited live checks. Prints redacted status only (no keys, URLs, rows or SQL parameters).

  python -m scripts.smoke_test --llm       # ONE tiny Haiku call: verifies key, model id, effort, token accounting
  python -m scripts.smoke_test --db        # single owner URL: views readable; writes blocked inside a read-only transaction
  python -m scripts.smoke_test --ask       # one end-to-end question (at most 6 model calls)
"""
import argparse

from database.connection import get_connection, safe_error
from intelligence.llm import AnthropicMessagesClient, LLMError
from intelligence.settings import load_model_config


def check_llm() -> int:
    cfg = load_model_config()
    try:
        res = AnthropicMessagesClient(cfg).complete('Reply with exactly {"ok": true}', "ping", 20, "smoke")
    except LLMError as exc:
        print(f"LLM FAILED: {exc.category}")
        return 1
    print(f"LLM OK: model={cfg.model} effort={cfg.effort} input_tokens={res.input_tokens} output_tokens={res.output_tokens} latency_ms={res.latency_ms}")
    return 0


def _try(label: str, sql: str, expect_error: bool) -> bool:
    try:
        with get_connection(env_var="DATABASE_URL") as conn:
            conn.read_only = True  # same mode the AI query runner uses
            with conn.cursor() as cur:
                cur.execute("SET LOCAL statement_timeout = 3000")
                cur.execute(sql)
                if cur.description:
                    cur.fetchone()
            conn.rollback()
        ok = not expect_error
        detail = "allowed" if ok else "UNEXPECTEDLY ALLOWED"
    except Exception as exc:
        ok = expect_error
        detail = type(exc).__name__ if expect_error else safe_error(exc)
    print(f"  {'PASS' if ok else 'FAIL'}  {label}: {detail}")
    return ok


def check_db() -> int:
    print("Read-only transaction checks (single owner DATABASE_URL; no separate role in use):")
    checks = [
        _try("read an approved view", "SELECT count(*) FROM datra.v_ai_orders", False),
        _try("read the knowledge index", "SELECT count(*) FROM datra.knowledge_chunks", False),
        _try("write blocked by read-only transaction", "UPDATE datra.orders SET order_total = order_total WHERE false", True),
        _try("DDL blocked by read-only transaction", "CREATE TABLE datra.zz_probe (x int)", True),
        _try("statement timeout cuts off a 30 s sleep", "SELECT pg_sleep(30)", True),
    ]
    print("ALL PASS" if all(checks) else "SOME CHECKS FAILED: do not use AI queries until fixed.")
    return 0 if all(checks) else 1


def check_ask() -> int:
    from scripts.ask import build_agent

    env = build_agent(use_rag=False).ask("What was the average delivery time in October 2024?")
    u = env.usage
    print(f"ASK status={env.status} llm_calls={u.llm_calls} (limit 6) repairs={u.repairs} tokens_in={u.input_tokens} tokens_out={u.output_tokens} "
          f"latency_ms={u.latency_ms} errors={u.error_categories} metrics={[(m.name, m.value) for m in env.metrics]}")
    return 0 if env.status == "ok" else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for f in ("--llm", "--db", "--ask"):
        ap.add_argument(f, action="store_true")
    a = ap.parse_args(argv)
    if not (a.llm or a.db or a.ask):
        ap.print_help()
        return 0
    rc = 0
    if a.llm:
        rc |= check_llm()
    if a.db:
        rc |= check_db()
    if a.ask:
        rc |= check_ask()
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
