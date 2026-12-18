# Datra: instructions for Claude (Phases 1-2)

## Scope
- Phase 2 = intelligence layer (`intelligence/`): document RAG, Text-to-SQL with SQLGlot validation, bounded LangGraph workflow, response envelope. No FastAPI, auth, frontend or deployment until the owner approves Phase 3.
- Phase 1 = data foundation: ingestion, cleaning, validation, SQL schema, loading, KPIs, optional weather enrichment, tests, docs.
- Do NOT implement Phase 3+ (FastAPI, auth, Next.js, frontend, deployment). Claude never makes paid Anthropic calls. Stop after Phase 2; wait for the owner's approval before building the backend.
- No Jupyter notebooks. Ordinary Python scripts, run as modules from the repo root.

## Models (kept separate)
- Coding agent: `.claude/settings.json` (Sonnet, medium effort).
- Datra's internal AI engine (Phase 2): `config/ai_engine.json` (Haiku 5.5, medium effort, `enabled: false`).

## Security: non-negotiable
- NEVER open, read, parse, inspect, echo, copy, modify or summarize the real `.env`, `.env.*` (except `.env.example`), or any credential store, shell history or environment dump.
- Never run commands that print environment variables, secrets, URLs or credentials. Never ask the owner to paste secrets into chat.
- Phase 1 only: credential-dependent scripts (`check_connection`, `migrate --apply`, `load_data --yes`, `reconcile`, `load_weather --yes`) may be run by Claude ONLY because the owner explicitly authorized it (dev database only). Look at their sanitized output only; never open `.env`, never print URLs or environment values, and report success only from their printed counts. Phase 1 authorization does NOT extend to Phase 2.
- Phase 2: Claude runs only offline work (`python -m pytest`, `python -m scripts.ai_eval`, `scripts.demo_offline`, `index_knowledge --dry-run --source csv`). Migrations 006/007, role creation, real indexing, `smoke_test`, `ask` and any paid Anthropic call are OWNER-RUN from a separate terminal; Claude reports only redacted owner-provided output and labels unrun checks pending. Owner decision: one `DATABASE_URL` with full owner authority for everything, no separate users/roles for now (AI queries are limited by the validator, read-only transactions, timeouts and caps). Datra's model is Haiku 5.5 medium only (`config/ai_engine.json`); never substitute another model.
- Do not bypass these rules through Bash, Python, git, subprocesses or any other tool. Keep approvals enabled.
- Never print connection strings or SQL parameters containing personal data; sanitize exceptions.
- No DROP, TRUNCATE or destructive replacement. External writes need explicit owner approval. Dev database/branch only.

## Privacy
- Omit customer names, emails, phones and street addresses from processed data, tables, exports and reports. Redact free-text feedback.
- Never send names, contact data, addresses, customer IDs or order IDs to external services.
- Do not invent store master data or fake missing records. The dataset is synthetic.

## Commands (PowerShell, repo root)
See README.md. Offline tests: `python -m pytest`.
