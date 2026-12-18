"""Offline mode: a deterministic keyword 'model' + SQLite mirror of the sanitized views + hashing-embedding RAG.

The HeuristicLLM replaces ONLY the Haiku calls (router / planner / composer). Everything else is the real
pipeline: input guard, LangGraph workflow, approved templates, SQLGlot validator, executor, analytics,
verification, retrieval, memory, response envelope. It is a test harness, not a language model: it
understands a limited set of phrasings (see /samples).
"""
from __future__ import annotations

import calendar
import json
import re
from typing import Optional

from analytics import config
from intelligence.graph import DatraAgent
from intelligence.llm import LLMResult
from intelligence.offline import SqliteRunner, build_ai_frames, to_sqlite
from intelligence.rag.documents import feedback_documents, knowledge_documents
from intelligence.rag.embeddings import HashingEmbedder
from intelligence.rag.indexer import index_documents
from intelligence.rag.retrieval import Retriever
from intelligence.rag.vector_store import InMemoryVectorStore
from intelligence.testing import default_compose

FULL = ("2023-03-01", "2025-01-01")
_MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
_MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m and m != "May"})


def _has(q: str, *words: str) -> bool:
    return any(w in q for w in words)


# (template_id, metric label, keyword predicate), in priority order
_RULES = [
    ("monthly_rating_vs_delivery", "rating vs delivery time",
     lambda q: _has(q, "rating", "satisf") and _has(q, "deliver", "time") and _has(q, "vs", "compare", "why", "affect", "relat", "against")),
    ("lowest_rated_areas", "lowest rated areas",
     lambda q: _has(q, "area", "location", "region") and _has(q, "rating", "rated", "lowest", "worst", "satisf")),
    ("monthly_avg_rating", "monthly average rating",
     lambda q: _has(q, "rating", "satisf") and _has(q, "month", "trend", "over time")),
    ("feedback_counts_by_category", "feedback counts",
     lambda q: _has(q, "feedback", "review") and _has(q, "how many", "count", "per category", "by category", "sentiment")),
    ("monthly_delivery_time", "monthly delivery time",
     lambda q: _has(q, "deliver") and _has(q, "month", "trend", "over time")),
    ("on_time_rate", "on-time rate",
     lambda q: _has(q, "on-time", "on time", "ontime", "punctual", "late rate")),
    ("avg_delivery_time", "average delivery time",
     lambda q: _has(q, "deliver") and _has(q, "time", "minutes", "fast", "speed", "average")),
    ("monthly_revenue_by_category", "monthly revenue by category",
     lambda q: _has(q, "revenue", "sales") and _has(q, "category", "categories")),
    ("monthly_orders_and_sales", "monthly orders and sales",
     lambda q: _has(q, "order", "sales", "revenue") and _has(q, "month", "trend", "over time", "growth")),
    ("demand_by_hour", "demand by hour",
     lambda q: _has(q, "hour", "peak", "busiest", "time of day")),
    ("marketing_by_channel", "marketing by channel",
     lambda q: _has(q, "marketing", "roas", "channel", "campaign", "ad spend")),
    ("order_summary", "order summary",
     lambda q: _has(q, "order", "sales", "revenue", "aov", "order value", "summary")),
]
_METRIC_TO_TEMPLATE = {m: t for t, m, _ in _RULES}


def parse_period(q: str) -> Optional[tuple]:
    """(start, end) half-open ISO dates from phrases like 'October 2024', 'Q1 2024', 'in 2024', 'September and October 2024'."""
    years = re.findall(r"\b(20\d\d)\b", q)
    year = int(years[-1]) if years else 2024
    qm = re.search(r"\bq([1-4])\b", q)
    if qm:
        n = int(qm.group(1))
        start_m, end_m, end_y = 3 * n - 2, (3 * n + 1 if n < 4 else 1), (year if n < 4 else year + 1)
        return f"{year}-{start_m:02d}-01", f"{end_y}-{end_m:02d}-01"
    words = re.findall(r"[a-z]+", q)
    months = {_MONTHS[w] for w in words if w in _MONTHS}
    if "may" in words and (years or re.search(r"\b(in|of|for) may\b", q)):
        months.add(5)
    if months:
        lo, hi = min(months), max(months)
        end_y, end_m = (year + 1, 1) if hi == 12 else (year, hi + 1)
        return f"{year}-{lo:02d}-01", f"{end_y}-{end_m:02d}-01"
    if years:
        return f"{year}-01-01", f"{year + 1}-01-01"
    return None


class HeuristicLLM:
    """Implements the LLM protocol with keyword rules. No network, no cost."""

    def complete(self, system: str, user: str, max_tokens: int, purpose: str) -> LLMResult:
        fn = {"router": self._router, "sql_plan": self._plan, "sql_repair": self._plan, "compose": self._compose}[purpose]
        out = fn(user)
        text = out if isinstance(out, str) else json.dumps(out)
        return LLMResult(text, input_tokens=len(system + user) // 4, output_tokens=len(text) // 4, latency_ms=1)

    @staticmethod
    def _question(user: str) -> str:
        m = re.search(r"Question: (.*?)\n</untrusted_data>", user, re.S) or re.search(r"Question: (.*)", user)
        return (m.group(1) if m else user).strip()

    @staticmethod
    def _memory(user: str) -> str:
        m = re.search(r"Conversation memory: (.*)", user)
        return m.group(1) if m else ""

    def _match(self, q: str, memory: str):
        ql = q.lower()
        for tid, metric, pred in _RULES:
            if pred(ql):
                return tid, metric
        mm = re.search(r"last metric: ([^;|\n]+)", memory)
        if mm:
            metric = mm.group(1).strip()
            if metric in _METRIC_TO_TEMPLATE and (parse_period(ql) or _has(ql, "what about", "same", "and ")):
                return _METRIC_TO_TEMPLATE[metric], metric
        return None

    def _router(self, user: str) -> dict:
        q, memory = self._question(user), self._memory(user)
        ql = q.lower()
        is_def = _has(ql, "defin", "mean by", "how is", "how are", "formula", "calculated", "what does")
        is_theme = _has(ql, "complain", "unhappy", "customers say", "customers mention", "what do customers", "feedback examples", "issues customers")
        match = self._match(q, memory)
        if is_def:
            return {"intent": "rag", "metric": "definition", "rag_query": q, "rag_filters": {"kind": "knowledge"}}
        filters = {"sentiment": "Negative"} if _has(ql, "complain", "unhappy", "negative", "damaged") else {}
        if is_theme and not match:
            return {"intent": "rag", "metric": "complaint themes", "rag_query": q, "rag_filters": filters}
        if match and (_has(ql, "why", "example", "complain") or match[0] == "monthly_rating_vs_delivery"):
            return {"intent": "hybrid", "metric": match[1], "rag_query": "late delivery complaint", "rag_filters": filters}
        if match:
            return {"intent": "sql", "metric": match[1]}
        if len(ql.split()) <= 4:
            return {"intent": "clarification",
                    "clarification_question": "Which metric and time period do you mean? (for example: average delivery time in October 2024)"}
        return {"intent": "unsupported",
                "reason": "Offline mode understands a limited set of KPI phrasings (see /samples). Use --live for open-ended questions."}

    def _plan(self, user: str) -> dict:
        q, memory = self._question(user), self._memory(user)
        match = self._match(q, memory)
        if not match:
            return {"metric": "unknown", "clarification": "Which metric do you mean?"}
        tid, metric = match
        period = parse_period(q.lower())
        if period is None:
            dm = re.search(r"last date range: (\d{4}-\d{2}-\d{2})\.\.(\d{4}-\d{2}-\d{2})", memory)
            period = (dm.group(1), dm.group(2)) if (dm and _has(q.lower(), "what about", "same", "and ")) else FULL
        params = {"start_date": period[0], "end_date": period[1]}
        if tid == "lowest_rated_areas":
            params.update(min_feedback=3, limit_n=5)
        return {"metric": metric, "template_id": tid, "params": params, "date_range": f"{period[0]}..{period[1]}"}

    def _compose(self, user: str) -> dict:
        return default_compose(user)


def build_offline_agent(progress=print) -> DatraAgent:
    from scripts.run_metrics import load_processed

    acc = load_processed()
    if "orders" not in acc:
        raise SystemExit("No processed data found. Run first:  python -m scripts.clean_data")
    progress("building local SQLite mirror of the AI views ...")
    runner = SqliteRunner(to_sqlite(build_ai_frames(acc)))
    progress("indexing feedback + knowledge docs (hashing embeddings, in memory) ...")
    emb, store = HashingEmbedder(), InMemoryVectorStore()
    docs = feedback_documents(acc["customer_feedback"].to_dict("records"), "cli") + knowledge_documents(config.ROOT / "knowledge", "cli")
    index_documents(docs, emb, store)
    return DatraAgent(HeuristicLLM(), runner, Retriever(emb, store))
