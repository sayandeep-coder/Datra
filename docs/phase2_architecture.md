# Phase 2 architecture

## Modules (`intelligence/`)
| Area | Files |
|---|---|
| Config/contracts | `settings.py` (model allowlist, budgets), `schemas.py` (Pydantic envelope v1.0, chart specs), `catalog.py` (approved views/columns) |
| Text-to-SQL | `templates.py` (12 approved templates), `sql_validator.py` (SQLGlot, fail closed), `sql_executor.py` (read-only txn, timeouts, cost ceiling, row cap), `offline.py` (SQLite mirror for tests) |
| RAG | `rag/documents.py` (chunking, contact guard), `rag/embeddings.py` (MiniLM, cache), `rag/vector_store.py` (in-memory + pgvector), `rag/retrieval.py`, `rag/indexer.py` |
| Workflow | `graph.py` (LangGraph StateGraph), `memory.py`, `guard.py`, `prompts.py`, `llm.py` (single budgeted Haiku adapter), `analytics_tools.py`, `verification.py` |
| Evaluation | `evaluation.py`, `testing.py`, `evaluation/questions.json` |

## Defence layers for SQL (the validator alone is not the boundary)
1. Input guard (regex) blocks injection/PII/destructive asks before any model call.
2. Prefer approved parameterized templates; user values are bound parameters, never interpolated.
3. SQLGlot AST validation: single SELECT/CTE, allowlisted views/columns/functions, no writes, SELECT INTO, locking, comments, system catalogs, unconstrained joins.
4. Execution on the single owner `DATABASE_URL` (owner decision: no separate role for now): read-only transaction, `SET LOCAL statement_timeout`/`lock_timeout`, EXPLAIN cost ceiling, fetch cap. Residual risk: the connection itself has full privileges, so a validator bypass would not be stopped by the database. Recommended later: `datra_readonly` from `database/roles_template.sql`.
5. Views expose no names, contacts, addresses, customer/store/partner ids or raw feedback text.
6. Verification: all figures must trace to results; causal language blocked; deterministic fallback.

## Budgets (per request)
6 model calls, 1 repair, 25 graph steps, 1024 output tokens/call, 10 s query timeout, 200 rows. Only token counts, latency and error categories are recorded; no prompts, rows or parameters.

## Session memory and checkpoints
`SessionMemory`: validated unique session ids, bounded summary (intent, metric, normalized filters), no cross-session reads, `reset_session`. A fresh graph and budget per request.
Later option (not built): LangGraph PostgreSQL checkpointer in its own `datra_ai` schema using a separate writer role with INSERT/UPDATE only there, never the read-only analytics role; thread id = session id, TTL cleanup job.

## Transport
`llm.py` posts to the Anthropic Messages REST endpoint with `requests` and `output_config: {"effort": "medium"}`. The official SDK is unverified here (blocked by OS policy); swap in behind the `LLM` protocol after owner verification.
