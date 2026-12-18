# Phase 2 checklist

Done and verified offline (Claude): modules for both pipelines, bounded LangGraph workflow, response envelope + chart specs, migrations 006/007 written, 126 offline tests pass, 28-question scripted evaluation 28/28 (security 6/6 tested cases; not a proof), requirements pinned, README, CLAUDE.md reconciled.

| Item | Status |
|---|---|
| Apply migrations 006/007 (writer URL) | PENDING (owner) |
| Separate read-only role | SKIPPED by owner decision (single `DATABASE_URL`, full authority); residual risk documented |
| `.env.example` extra URL placeholders | NOT NEEDED (single URL) |
| Install sentence-transformers, `--check-model` dim = 384 | PENDING (owner) |
| Index feedback + knowledge, `--benchmark` | PENDING (owner) |
| `smoke_test --db` (read-only transaction checks) | PENDING (owner) |
| `smoke_test --llm` / `--ask` (Haiku 5.5, effort medium accepted?) | PENDING (owner) |
| Official Anthropic SDK compatibility | PENDING / blocked by OS policy here |
| Live (Haiku) evaluation of the 28 questions | PENDING (owner) |

Stop: Phase 3 (backend) waits for the owner's approval.
