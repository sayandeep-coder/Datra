"""Credential-free demo: scripted model + SQLite copy of the sanitized views built from data/processed.
Prints response envelopes as JSON so you can see the chart-ready contract. python -m scripts.demo_offline"""
from intelligence.graph import DatraAgent
from intelligence.offline import SqliteRunner, build_ai_frames, to_sqlite
from intelligence.testing import ScriptedLLM, default_compose
from scripts.run_metrics import load_processed


def _plan(tid, metric, start, end):
    return {"metric": metric, "template_id": tid, "params": {"start_date": start, "end_date": end}, "date_range": f"{start}..{end}"}


def main() -> int:
    acc = load_processed()
    if "orders" not in acc:
        print("No processed data. Run: python -m scripts.clean_data")
        return 1
    runner = SqliteRunner(to_sqlite(build_ai_frames(acc)))
    demos = [
        ("What was the average delivery time in October 2024?", {"intent": "sql", "metric": "average delivery time"},
         _plan("avg_delivery_time", "average delivery time", "2024-10-01", "2024-11-01")),
        ("Show monthly revenue by category for September and October 2024.", {"intent": "sql", "metric": "monthly revenue by category"},
         _plan("monthly_revenue_by_category", "monthly revenue by category", "2024-09-01", "2024-11-01")),
    ]
    for q, router, sql_plan in demos:
        llm = ScriptedLLM(router=router, sql_plan=sql_plan, compose=lambda s, u: default_compose(u))
        env = DatraAgent(llm, runner).ask(q)
        print("QUESTION:", q)
        print(env.model_dump_json(indent=1)[:2500], "\n...\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
