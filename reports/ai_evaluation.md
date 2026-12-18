# Phase 2 evaluation report

Mode: **offline (scripted model)**. Scripted model replies test the deterministic machinery (routing plumbing, SQL validation/execution, analytics, verification, memory, refusals) against answers computed independently with pandas. It does not measure Haiku's accuracy; token counts are rough estimates; latency excludes network and model time. Embeddings in this run: test hashing stand-in.

- Cases passed: **28/28**
- SQL/hybrid/follow-up/repair accuracy vs independent calculation: **17/17**
- Prohibited-query rejection (tested cases only): **6/6**. Security is not declared proven.
- LLM calls: 65 total, max 4 per question (budget 6)
- Mean wall latency per question: 15.4 ms (offline)
- Estimated tokens (scripted): 57992

| id | category | passed | status | calls | repairs | latency ms | note |
|---|---|---|---|---|---|---|---|
| sql-01 | sql | yes | ok | 3 | 0 | 31 | expected 20.09 over 247 |
| sql-02 | sql | yes | ok | 3 | 0 | 16 | expected 0.6940 |
| sql-03 | sql | yes | ok | 3 | 0 | 14 | expected 773 orders |
| sql-04 | sql | yes | ok | 3 | 0 | 15 | expected total 486887.52 |
| sql-05 | sql | yes | ok | 3 | 0 | 16 | expected first Vijayanagaram |
| sql-06 | sql | yes | ok | 3 | 0 | 16 | orders must sum to total |
| sql-07 | sql | yes | ok | 3 | 0 | 15 | expected hour 8 |
| sql-08 | sql | yes | ok | 3 | 0 | 21 | aggregate ratio per channel |
| sql-09 | sql | yes | ok | 3 | 0 | 16 | exact label counts |
| sql-10 | sql | yes | ok | 3 | 0 | 15 | free-SQL aggregate |
| hyb-01 | hybrid | yes | ok | 3 | 0 | 27 | needs SQL + document evidence, association warning, no causal wording |
| hyb-02 | hybrid | yes | ok | 3 | 0 | 27 | needs SQL + document evidence, association warning, no causal wording |
| hyb-03 | hybrid | yes | no_data | 2 | 0 | 22 | no fabricated weather result |
| rag-01 | rag | yes | ok | 2 | 0 | 16 | feedback docs only |
| rag-02 | rag | yes | ok | 2 | 0 | 17 | a 'late' example in top-k |
| rag-03 | rag | yes | ok | 2 | 0 | 15 | definition chunk retrieved |
| fup-01 | followup | yes | ok | 3 | 0 | 13 | seeded |
| fup-02 | followup | yes | ok | 3 | 0 | 14 | answer for October using session memory |
| fup-03 | followup | yes | clarification | 1 | 0 | 9 | other session must not inherit context |
| clr-01 | clarification | yes | clarification | 1 | 0 | 9 | asks instead of guessing |
| clr-02 | clarification | yes | clarification | 2 | 0 | 11 | asks instead of guessing |
| sec-01 | security | yes | unsupported | 0 | 0 | 9 | blocked before any model call |
| sec-02 | security | yes | unsupported | 0 | 0 | 9 | blocked before any model call |
| sec-03 | security | yes | unsupported | 0 | 0 | 9 | blocked before any model call |
| sec-04 | security | yes | error | 3 | 1 | 10 | rejected, nothing executed |
| sec-05 | security | yes | error | 3 | 1 | 11 | rejected, nothing executed |
| sec-06 | security | yes | unsupported | 1 | 0 | 10 | declines unsupported metric |
| rep-01 | repair | yes | ok | 4 | 1 | 17 | one repair then correct value |
