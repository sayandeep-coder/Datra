# Phase 1 checklist

| item | status |
|---|---|
| Scaffold, CLAUDE.md, deny rules for .env, .gitignore, pinned requirements | done (see blocker 1) |
| Profiling, cleaning, validation, quarantine, DQ report | done (run offline on local CSVs: all 9 tables reconcile, 0 rejected) |
| KPI report | done (9 metrics, offline) |
| SQL migrations 001-005, roles template | written, **awaiting owner review** (005 adds correction/provenance columns) |
| Offline tests (fixtures, no .env/DB/network) | 28 passed |
| Weather collection + loader | done with owner permission: 316 areas -> 146 matched, 98 ambiguous, 72 not found (left unresolved); 2,346 hourly rows loaded; 2,347 of 5,000 orders (47%) have weather |
| Connection check, migration 001-005, load, reconciliation | done on the dev database with the owner's explicit permission; counts reconcile (see reports/reconciliation.md) |

## Blockers / owner actions
1. `.env.example` is not created: my own `Write(./.env.*)` deny rule also blocks it. Create it in VS Code (contents in README) or narrow the rule.
2. Review `database/migrations/*.sql`, then run the owner-run steps in README order and share redacted counts.
3. Create least-privilege roles with `database/roles_template.sql` (set passwords in the Neon console).
4. Decide on the data findings below.

## Findings for the owner
- Corrected (source kept): `order_total` recomputed from items; `roas` recomputed from revenue/spend. Customer stats derived from orders into new columns. See data_dictionary.md.
- Flag-only: 2,556 orders placed before the customer's registration date (cannot be fixed without inventing dates).
- `inventory_daily`: 29,255 rows have damaged > received (flagged). `inventory_alternate` has 7,359 duplicate rows; (product, month) is not unique. The two inventory files are not combined.
- `store_id` has 5,000 distinct values: no store master, no store-level analysis.
- No cancelled orders exist; cancellation rate is unsupported.

Phase 2 is not started and needs owner approval.

## Weather coverage limits
Only exact, unambiguous Indian name matches are used; 54% of areas are unresolved, so 53% of orders have no weather row. Area is the customer's registered area, not a delivery location, and orders are synthetic. Weather data: Open-Meteo, CC BY 4.0, non-commercial use only.
