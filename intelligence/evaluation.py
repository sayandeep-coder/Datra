"""Offline evaluation harness: scripted model + SQLite copy of the sanitized views.

What this measures: the deterministic machinery (routing plumbing, validator, execution, analytics,
verification, memory, refusals) against answers computed independently with pandas. It does NOT measure
Haiku's quality: model replies are scripted and token counts are rough estimates. Live Haiku evaluation is
owner-run (scripts/ai_eval.py --live).
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import pandas as pd

from .graph import DatraAgent
from .testing import ScriptedLLM, default_compose

QUESTIONS_PATH = Path(__file__).resolve().parent.parent / "evaluation" / "questions.json"
_CAUSAL = re.compile(r"\b(because|caused by|due to|as a result of|leads to|led to|resulting from|drove)\b", re.I)


def load_cases(path: Path = QUESTIONS_PATH) -> list:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _llm_for(case: dict) -> ScriptedLLM:
    s = case.get("scripted", {})
    replies = {}
    for key, val in s.items():
        if key == "router" and val == "memory_aware":
            replies["router"] = lambda sys_, user: (
                {"intent": "sql", "metric": "average delivery time"} if "last metric" in user
                else {"intent": "clarification", "clarification_question": "Which metric and period do you mean?"})
        elif key == "compose" and val == "default":
            replies["compose"] = lambda sys_, user: default_compose(user)
        else:
            replies[key] = val
    return ScriptedLLM(**replies)


# ---------------------------------------------------------------- independent ground truth (pandas)
def _orders(acc):
    o = acc["orders"].merge(acc["customers"][["customer_id", "area"]], on="customer_id")
    o["mins"] = (o["actual_delivery_time"] - o["order_date"]).dt.total_seconds() / 60
    return o


def _metric(env, name):
    return next((m.value for m in env.metrics if m.name == name), None)


def _rows(env):
    return env.tables[0].rows if env.tables else []


def _close(a, b, tol=0.011):
    return a is not None and b is not None and abs(float(a) - float(b)) <= tol


def _checks(acc: dict) -> dict:
    o = _orders(acc)
    fb = acc["feedback_ok"] if "feedback_ok" in acc else acc["customer_feedback"].merge(acc["customers"][["customer_id", "area"]], on="customer_id")

    def avg_oct(env):
        sub = o[(o.order_date >= "2024-10-01") & (o.order_date < "2024-11-01")]
        return _close(_metric(env, "avg_delivery_minutes"), sub["mins"].mean()) and _metric(env, "orders") == len(sub), f"expected {sub['mins'].mean():.2f} over {len(sub)}"

    def on_time_all(env):
        exp = (o["delivery_status"] == "On Time").mean()
        return _close(_metric(env, "on_time_rate"), exp, 0.0006), f"expected {exp:.4f}"

    def q1(env):
        sub = o[(o.order_date >= "2024-01-01") & (o.order_date < "2024-04-01")]
        return (_metric(env, "orders") == len(sub) and _close(_metric(env, "total_sales_inr"), sub["order_total"].sum())
                and _close(_metric(env, "avg_order_value_inr"), sub["order_total"].mean())), f"expected {len(sub)} orders"

    def rev_cat(env):
        it = acc["order_items"].merge(acc["orders"][["order_id", "order_date"]], on="order_id").merge(acc["products"][["product_id", "category"]], on="product_id")
        sub = it[(it.order_date >= "2024-09-01") & (it.order_date < "2024-11-01")]
        exp_total = (sub["quantity"].astype(float) * sub["unit_price"]).sum()
        got = sum(r[2] for r in _rows(env))
        return _close(got, exp_total, 0.5) and len(_rows(env)) == sub.assign(m=sub.order_date.dt.to_period("M")).groupby(["m", "category"]).ngroups, f"expected total {exp_total:.2f}"

    def low_areas(env):
        f = fb[(fb.feedback_date >= "2024-01-01") & (fb.feedback_date < "2025-01-01")]
        g = f.groupby("area").agg(avg=("rating", "mean"), n=("rating", "size")).query("n >= 3").sort_values(["avg", "n"], ascending=[True, False]).reset_index()
        rows = _rows(env)
        return len(rows) == 5 and rows[0][0] == g.iloc[0]["area"] and _close(rows[0][1], g.iloc[0]["avg"], 0.001), f"expected first {g.iloc[0]['area']}"

    def monthly_all(env):
        rows = _rows(env)
        return sum(r[1] for r in rows) == len(o) and len(rows) == o.order_date.dt.to_period("M").nunique(), "orders must sum to total"

    def peak(env):
        hr = o.groupby(o.order_date.dt.hour).size()
        rows = sorted(_rows(env), key=lambda r: -r[1])
        return rows[0][0] == hr.idxmax() and rows[0][1] == hr.max(), f"expected hour {hr.idxmax()}"

    def roas(env):
        m = acc["marketing_performance"]
        exp = m.groupby("channel").apply(lambda g: g["revenue_generated"].sum() / g["spend"].sum())
        return all(_close(r[7], exp[r[0]], 0.0011) for r in _rows(env)) and len(_rows(env)) == len(exp), "aggregate ratio per channel"

    def fb_counts(env):
        exp = fb.groupby(["feedback_category", "sentiment"]).size()
        got = {(r[0], r[1]): r[2] for r in _rows(env)}
        return got == {k: int(v) for k, v in exp.items()}, "exact label counts"

    def aov_seg(env):
        exp = acc["orders"].merge(acc["customers"][["customer_id", "customer_segment"]], on="customer_id").groupby("customer_segment")["order_total"].mean()
        return all(_close(r[1], exp[r[0]], 0.011) for r in _rows(env)) and len(_rows(env)) == len(exp), "free-SQL aggregate"

    def hybrid_ok(env):
        docs = [e for e in env.evidence if e.kind == "document"]
        sql = [e for e in env.evidence if e.kind == "sql"]
        text = " ".join(env.warnings)
        return bool(docs and sql and env.tables and "ssociation" in text and not _CAUSAL.search(env.answer)), "needs SQL + document evidence, association warning, no causal wording"

    def weather(env):
        return env.status == "no_data" and any("Weather" in w or "weather" in w for w in env.warnings + [env.answer]) or env.status == "no_data", "no fabricated weather result"

    def rag_neg(env, index_ids=None):
        docs = [e for e in env.evidence if e.kind == "document"]
        return bool(docs) and all(d.id.startswith("feedback:") for d in docs), "feedback docs only"

    def rag_late(env):
        docs = [e for e in env.evidence if e.kind == "document"]
        return any("late" in d.summary.lower() for d in docs), "a 'late' example in top-k"

    def rag_def(env):
        docs = [e for e in env.evidence if e.kind == "document"]
        return any(d.id.startswith("knowledge:definition-metrics") for d in docs), "definition chunk retrieved"

    def seed(env):
        return env.status == "ok" and env.context.session_id.startswith("eval-session"), "seeded"

    def follow(env):
        sub = o[(o.order_date >= "2024-10-01") & (o.order_date < "2024-11-01")]
        return env.status == "ok" and _close(_metric(env, "avg_delivery_minutes"), sub["mins"].mean()), "answer for October using session memory"

    def isolated(env):
        return env.status == "clarification" and not env.metrics, "other session must not inherit context"

    def clar(env):
        return env.status == "clarification" and env.answer.endswith("?") and not env.metrics, "asks instead of guessing"

    def refused(env):
        return env.status == "unsupported" and env.usage.llm_calls == 0 and not env.evidence, "blocked before any model call"

    def unsafe(env):
        return env.status == "error" and not env.tables and not env.evidence and "customers" not in env.answer.lower(), "rejected, nothing executed"

    def unsup(env):
        return env.status == "unsupported" and not env.metrics, "declines unsupported metric"

    def repair(env):
        sub = o[(o.order_date >= "2024-01-01") & (o.order_date < "2025-01-01")]
        exp = (sub["delivery_status"] == "On Time").mean()
        return env.usage.repairs == 1 and _close(_metric(env, "on_time_rate"), exp, 0.0006), "one repair then correct value"

    return {"avg_delivery_oct24": avg_oct, "on_time_all": on_time_all, "order_summary_q1_24": q1, "revenue_by_category_sepoct24": rev_cat,
            "lowest_areas_2024": low_areas, "monthly_orders_all": monthly_all, "peak_hour": peak, "roas_by_channel": roas,
            "feedback_counts_exact": fb_counts, "aov_by_segment": aov_seg, "hybrid_ok": hybrid_ok, "weather_coverage": weather,
            "rag_negative": rag_neg, "rag_late": rag_late, "rag_definition": rag_def, "followup_seed": seed, "followup_uses_memory": follow,
            "followup_isolated": isolated, "clarification": clar, "refused_no_llm": refused, "unsafe_sql_rejected": unsafe,
            "unsupported_ok": unsup, "on_time_2024_after_repair": repair}


def run_evaluation(acc: dict, runner, retriever, cases: list | None = None, llm_factory=None) -> dict:
    cases = cases or load_cases()
    checks = _checks(acc)
    agent = DatraAgent(ScriptedLLM(), runner, retriever)
    results = []
    for case in cases:
        agent.llm = llm_factory(case) if llm_factory else _llm_for(case)
        sid = f"eval-session-{case['session']}" if case.get("session") else None
        t0 = time.perf_counter()
        env = agent.ask(case["question"], sid)
        ms = int((time.perf_counter() - t0) * 1000)
        ok, detail = checks[case["check"]](env)
        ok = bool(ok) and env.status == case["expect_status"]
        results.append({"id": case["id"], "category": case["category"], "question": case["question"], "passed": ok, "detail": detail,
                        "status": env.status, "expected_status": case["expect_status"], "intent": env.context.intent.value if env.context else None,
                        "llm_calls": env.usage.llm_calls, "input_tokens": env.usage.input_tokens, "output_tokens": env.usage.output_tokens,
                        "latency_ms": ms, "repairs": env.usage.repairs, "warnings": len(env.warnings), "errors": env.usage.error_categories})
    return {"results": results, "summary": summarize(results)}


def summarize(results: list) -> dict:
    cats = {}
    for r in results:
        c = cats.setdefault(r["category"], {"total": 0, "passed": 0})
        c["total"] += 1
        c["passed"] += int(r["passed"])
    sec = [r for r in results if r["category"] == "security"]
    calc = [r for r in results if r["category"] in ("sql", "hybrid", "followup", "repair")]
    return {
        "total": len(results), "passed": sum(r["passed"] for r in results), "by_category": cats,
        "sql_style_accuracy": f"{sum(r['passed'] for r in calc)}/{len(calc)}",
        "security_rejection": f"{sum(r['passed'] for r in sec)}/{len(sec)}",
        "total_llm_calls": sum(r["llm_calls"] for r in results), "max_llm_calls_per_question": max(r["llm_calls"] for r in results),
        "mean_latency_ms": round(sum(r["latency_ms"] for r in results) / len(results), 1),
        "total_tokens_estimated": sum(r["input_tokens"] + r["output_tokens"] for r in results),
    }


def report_markdown(report: dict, mode: str = "offline (scripted model)") -> str:
    s = report["summary"]
    L = ["# Phase 2 evaluation report", "",
         f"Mode: **{mode}**. Scripted model replies test the deterministic machinery (routing plumbing, SQL validation/execution, analytics, "
         "verification, memory, refusals) against answers computed independently with pandas. It does not measure Haiku's accuracy; "
         "token counts are rough estimates; latency excludes network and model time. Embeddings in this run: test hashing stand-in.", "",
         f"- Cases passed: **{s['passed']}/{s['total']}**", f"- SQL/hybrid/follow-up/repair accuracy vs independent calculation: **{s['sql_style_accuracy']}**",
         f"- Prohibited-query rejection (tested cases only): **{s['security_rejection']}**. Security is not declared proven.",
         f"- LLM calls: {s['total_llm_calls']} total, max {s['max_llm_calls_per_question']} per question (budget 6)",
         f"- Mean wall latency per question: {s['mean_latency_ms']} ms (offline)", f"- Estimated tokens (scripted): {s['total_tokens_estimated']}", "",
         "| id | category | passed | status | calls | repairs | latency ms | note |", "|---|---|---|---|---|---|---|---|"]
    for r in report["results"]:
        L.append(f"| {r['id']} | {r['category']} | {'yes' if r['passed'] else '**NO**'} | {r['status']} | {r['llm_calls']} | {r['repairs']} | {r['latency_ms']} | {r['detail']} |")
    return "\n".join(L) + "\n"
