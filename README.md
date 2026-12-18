# Datra: Talk to Your Data

Agentic AI conversational BI platform. **Phase 1** (data foundation) and **Phase 2** (intelligence layer: document RAG, Text-to-SQL, bounded LangGraph workflow, response envelope) are implemented. No API, auth or frontend yet. The dataset is synthetic (Blinkit-style), not verified company records.

## Layout
```
data/            owner CSVs directly here (also data/raw/ supported); processed/ supplementary/ rejects/ (git-ignored)
analytics/       config, ingestion, cleaning, validation, metrics, weather, pipeline
database/        connection, migrations/*.sql, migrate, loaders, reconcile, views, roles_template.sql
scripts/         thin entry points (python -m scripts.<name>)
tests/ docs/ reports/ config/   (config/ai_engine.json = Phase 2 model config, disabled)
```

## Setup (Windows PowerShell, repo root)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
Create `.env` yourself in VS Code from `.env.example` (`DATABASE_URL`, `ANTHROPIC_API_KEY`). Never paste secrets into chat. Use a dedicated Neon dev branch and prefer `sslmode=verify-full&sslrootcert=system` in the URL.

## Offline steps (no database, no .env, no network)
```powershell
python -m pytest
python -m scripts.profile_data
python -m scripts.clean_data
python -m scripts.run_metrics
```
Outputs: `reports/data_profile.md`, `reports/data_quality_report.md`, `reports/kpi_report.md`, `data/processed/*.csv` (PII-free), `data/rejects/*_rejected.csv`.

## Owner-run steps (need DATABASE_URL; run in your own terminal after reviewing the SQL)
Run in this order:
```powershell
python -m scripts.check_connection
python -m scripts.migrate
python -m scripts.migrate --apply
python -m scripts.load_data
python -m scripts.load_data --yes
python -m scripts.reconcile
```
`migrate` and `load_data` are dry runs unless `--apply` / `--yes` is given. Share only the redacted status/counts they print.

Optional weather enrichment (sends only area names and dates to Open-Meteo, non-commercial use, attribution https://open-meteo.com/):
```powershell
python -m scripts.collect_weather --max-locations 20
python -m scripts.load_weather
python -m scripts.load_weather --yes
```

See `docs/data_dictionary.md` and `docs/phase1_checklist.md`.


# Phase 2: intelligence layer

Package `intelligence/`. Model: **Claude Haiku 5.5** (`claude-haiku-5-5`), effort `medium`, set in `config/ai_engine.json` (disabled by default; set `"enabled": true` yourself when you run live checks). The coding agent's model (`.claude/settings.json`) is separate. Other model ids are rejected by `intelligence/settings.py`.

## How a question flows
Router (sql / rag / hybrid / clarification / unsupported) -> SQL planner (approved parameterized template, or model SQL) -> SQLGlot fail-closed validator -> read-only execution -> deterministic analytics + typed chart spec -> optional document retrieval -> composer -> verification (every number must come from query results; no causal claims; only real citations) -> versioned `ResponseEnvelope` (schema_version 1.0). Input guard blocks prompt-injection, secrets, PII and destructive requests before any model call. Per-request budget: 6 model calls, 1 SQL repair, 25 graph steps, 10 s query timeout, 200 rows.

Numbers always come from SQL/pandas, never from RAG or the model. Retrieved feedback/knowledge text is untrusted data, fenced in prompts, and scrubbed from secrets.

## Offline (Claude-safe; no database, key or network)
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest                       # 126 offline tests
.\.venv\Scripts\python.exe -m scripts.ai_eval              # 28-question evaluation -> reports/ai_evaluation.md
.\.venv\Scripts\python.exe -m scripts.demo_offline         # scripted model + SQLite copy of the AI views
.\.venv\Scripts\python.exe -m scripts.index_knowledge --dry-run --source csv
```

## Owner-run live verification (separate terminal; Claude does not run these)
Fill your local `.env` yourself. Needed names: `ANTHROPIC_API_KEY`; one `DATABASE_URL` with full owner authority is used for everything (migrations, indexing and AI queries); no separate roles for now. `MIGRATION_DATABASE_URL` / `INDEX_DATABASE_URL` are optional overrides and can stay unset. Use a dev Neon branch. Because the URL has full authority, AI query safety rests on the input guard, the SQLGlot validator, the sanitized `v_ai_*` allowlist, a read-only transaction, timeouts and row/cost caps, not on database privileges. Separating a read-only role later is a config change (see `database/roles_template.sql`).

1. Preview migrations 006/007 (views for the AI, pgvector tables): `python -m scripts.migrate` then apply with the writer URL: `python -m scripts.migrate --apply`.
2. (Skipped by owner decision: no separate roles.)
3. Install the embedding model on your machine: `pip install sentence-transformers`, then `python -m scripts.index_knowledge --check-model` (must print dim=384).
4. Index: `python -m scripts.index_knowledge --source db` (re-run is a no-op for unchanged chunks); `--benchmark` measures search latency before any ANN index is added.
5. Read-only transaction checks: `python -m scripts.smoke_test --db`.
6. Budgeted Haiku checks: set `"enabled": true` in `config/ai_engine.json`, then `python -m scripts.smoke_test --llm`, then `--ask`, then `python -m scripts.ask --chat`.
Share only the printed (redacted) summaries when reporting results.

## Limitations and blockers
- **Pending live checks**: migrations 006/007, read-only role, pgvector indexing, real embedding dimension, Haiku smoke test and live evaluation have NOT been run.
- The official Anthropic SDK cannot load here (an Application Control policy blocks its `jiter` DLL), so `intelligence/llm.py` talks to the Messages REST API with `requests`. SDK compatibility is unverified; accepted `output_config.effort` for Haiku 5.5 must be confirmed by the smoke test.
- LangGraph `MemorySaver` (needs `ormsgpack`) is blocked by the same policy; session memory is our own isolated in-memory store. A PostgreSQL checkpointer is designed, not built (docs/phase2_architecture.md).
- Evaluation here uses a scripted model: it tests the deterministic machinery, not Haiku quality or token cost. Security results cover tested cases only; security is not proven.
- Feedback text has only ~25 distinct sentences over 5,000 rows, and its sentiment/category labels are statistically independent; themes are illustrative, not representative statistics.
- `area` is the customer's area, not a delivery location. Weather covers ~47% of orders. Dataset is synthetic.


## Terminal client (`cli/`)
Live by default: Claude Haiku 5.5 through the Anthropic API (key from your `.env`) and your Neon database, with the full LangGraph workflow, Text-to-SQL and document RAG. Progress of each graph node streams as it finishes, then the verified answer streams, followed by metrics, tables, ASCII charts, evidence and usage.
```powershell
.\.venv\Scripts\python.exe -m scripts.migrate --apply         # once: AI views (006) + pgvector tables (007)
.\.venv\Scripts\python.exe -m cli                              # interactive chat
.\.venv\Scripts\python.exe -m cli "What was the average delivery time in October 2024?"
.\.venv\Scripts\python.exe -m cli --selftest                   # 20 sample questions across SQL, RAG, hybrid, follow-up, clarification, security
```
Chat commands: `/samples`, `/run N`, `/trace`, `/stream`, `/json`, `/new`, `/status`, `/quit`. A start-up check reports what is missing (views, index, key) with the exact fix. Document search needs `pip install sentence-transformers` and `python -m scripts.index_knowledge --source db`; until then SQL questions work and RAG is reported as off. `--offline` runs a keyword stand-in model on local data for harness testing only.
Streaming note: the answer is streamed only after verification (every number checked against query results), so unverified model text is never shown.


## Data corrections, statistics and feedback enrichment
```powershell
.\.venv\Scripts\python.exe -m scripts.clean_data          # raw -> Data/processed (existing step)
.\.venv\Scripts\python.exe -m scripts.enrich_data         # corrections + labelled synthetic feedback text (adds columns only)
.\.venv\Scripts\python.exe -m scripts.run_statistics      # reports/statistical_analysis.md + knowledge/report_statistical_findings.md
```
To publish to the database (dev branch): `python -m scripts.migrate --apply` (008), `python -m scripts.load_enrichment --yes`, then `python -m scripts.index_knowledge --source db` to refresh the document index.

- **Missing values:** none are genuinely missing. The only nulls are structural (customers with no orders; delay reasons only on delayed orders), so nothing is imputed.
- **Relationships:** 33 tests with multiple-comparison correction; only two are meaningful and both are mechanical (stock received vs damaged stock; order value vs quantity). Ratings are not related to delivery time, delay, distance, order value, category, payment method or weather.
- **Enrichment is synthetic and labelled** (`feedback_text_source = synthetic_template_v1`; originals kept). It fixes a real inconsistency: 69% of the original "Delivery was late" comments were on on-time orders. See `reports/data_enrichment.md`.

## Phase 4: frontend (Next.js)

`frontend/` is a Next.js (App Router, TypeScript, Tailwind) chat workspace for the Phase 3 API. The browser only talks to
its own origin (`/api/*`); a streaming route handler (`app/api/[...path]/route.ts`) forwards to the backend, so the
session cookie is same-origin and the backend URL never reaches the browser.

Configuration (`frontend/.env`, server-side only, no secrets): `BACKEND_URL=http://127.0.0.1:8000` (default if unset).
Backend `.env` (owner-supplied): `ADMIN_USERNAME`, `ADMIN_PASSWORD` (or `ADMIN_PASSWORD_HASH`), `SESSION_SECRET`,
`FRONTEND_ORIGINS=http://localhost:3000`, `BACKEND_INSECURE_COOKIES=1` (plain-http local dev only).

Start order (PowerShell, repo root), each in its own terminal:

```powershell
.\.venv\Scripts\python.exe -m scripts.migrate --apply      # once: creates the datra_app chat schema (owner-run)
.\.venv\Scripts\python.exe -m scripts.run_backend           # API on :8000
cd frontend; npm install; npm run dev                       # UI on :3000
```

Checks: `npm run typecheck`, `npm run lint`, `npm test`, `npm run build`. The scripts use `--webpack`: on machines where
Windows Application Control blocks Next's native SWC binary, Next falls back to its WASM compiler, which Turbopack cannot use.
