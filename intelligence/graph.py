"""Bounded LangGraph workflow: router -> (SQL plan/execute + analytics) / (document retrieval) -> compose+verify -> finalize.

One shared (budgeted) LLM adapter serves the reasoning nodes; exact numbers come only from the
SQL tool and deterministic analytics. State holds plain JSON-friendly values only, so the
in-memory checkpointer can persist it per session (thread_id = session id).
"""
from __future__ import annotations

import json
import re
from datetime import date
from typing import Any, Optional, TypedDict

from langgraph.graph import END, START, StateGraph

try:  # LangGraph's in-memory checkpointer needs a native serializer (ormsgpack); optional
    from langgraph.checkpoint.memory import MemorySaver
except ImportError:  # e.g. blocked by an OS application-control policy: SessionMemory still isolates sessions
    MemorySaver = None

from . import prompts
from .analytics_tools import is_empty_aggregate
from .catalog import DATA_END, DATA_START
from .guard import DEFAULT_REFUSAL, REFUSALS, check_question, scrub_output
from .llm import BudgetedLLM, LLM, LLMError, LLMOutputError, UsageTracker, parse_json_model
from .memory import SessionMemory, new_session_id, valid_session_id
from .schemas import (ComposeOutput, Evidence, Intent, Metric, QuestionContext, ResponseEnvelope, RouterDecision, SQLPlan, UsageInfo)
from .settings import Budget
from .sql_executor import QueryError, QueryRunner
from .sql_validator import SQLRejected
from .templates import TEMPLATE_BY_ID
from .tool_registry import ToolContext, ToolRegistry
from .verification import deterministic_answer, numbers_in

REPAIRABLE_EXEC = {"unknown_column", "syntax_error", "bad_value", "database_error", "unknown_relation"}
RAG_FILTER_VALUES = {
    "feedback_category": {"Delivery", "Customer Service", "Product Quality", "App Experience"},
    "sentiment": {"Positive", "Neutral", "Negative"},
    "kind": {"feedback", "knowledge"},
}


class State(TypedDict, total=False):
    question: str
    session_id: str
    memory_ctx: str
    intent: str
    router: dict
    status: str
    answer: str
    plan: dict
    result: dict
    metrics: list
    tables: list
    charts: list
    facts: dict
    chunks: list
    evidence: list
    warnings: list
    follow_ups: list
    error: str
    template_id: Optional[str]
    envelope: Optional[dict]


class AgentDeps:
    def __init__(self, llm: BudgetedLLM, runner: QueryRunner, retriever, budget: Budget, memory: SessionMemory, tools: Optional[ToolRegistry] = None):
        self.llm, self.runner, self.retriever, self.budget, self.memory = llm, runner, retriever, budget, memory
        # every data/analytics/verification capability is reached through the allowlisted registry, never directly
        self.tools = tools or ToolRegistry(ToolContext(runner, retriever, budget))


def _tag(exc) -> str:
    d = getattr(exc, "detail", "")
    return f"llm:{exc.category}" + (f"[{d}]" if d else "")


def _warn(state: State, *items: str) -> list:
    return list(state.get("warnings", [])) + [i for i in items if i]


# ---------------------------------------------------------------- nodes
def make_nodes(d: AgentDeps) -> dict:
    def router(state: State) -> dict:
        q = state["question"]
        refusal = check_question(q, d.budget.max_question_chars)
        if refusal:
            return {"intent": "unsupported", "status": "unsupported", "answer": REFUSALS.get(refusal, DEFAULT_REFUSAL),
                    "warnings": _warn(state, f"blocked:{refusal}")}
        try:
            res = d.llm.complete(prompts.ROUTER_SYSTEM, prompts.router_user(q, state.get("memory_ctx", "")), 1000, "router")
            dec = parse_json_model(res.text, RouterDecision)
        except LLMError as exc:
            return {"intent": "unsupported", "status": "error", "answer": "I couldn't process that request right now. Please try again.",
                    "warnings": _warn(state, _tag(exc))}
        out = {"router": dec.model_dump(mode="json"), "intent": dec.intent.value}
        if dec.intent == Intent.clarification:
            out.update(status="clarification", answer=dec.clarification_question)
        elif dec.intent == Intent.unsupported:
            out.update(status="unsupported", answer=DEFAULT_REFUSAL if not dec.reason else
                       f"I can't answer that from the available business data. {dec.reason}")
        return out

    def _run_plan(plan: SQLPlan) -> tuple:
        out = d.tools.call("execute_sql", {"template_id": plan.template_id, "sql": plan.sql, "params": plan.params})
        return TEMPLATE_BY_ID.get(plan.template_id or ""), out

    def plan_sql(state: State) -> dict:
        q, rt = state["question"], state.get("router", {})
        found = d.tools.call("discover_schema", {"question": q, "metric": rt.get("metric")})
        schema, tmpl_text = found["schema"], found["templates"]
        try:
            user_msg = prompts.planner_user(q, schema, tmpl_text, rt, state.get("memory_ctx", ""))
            try:
                res = d.llm.complete(prompts.PLANNER_SYSTEM, user_msg, 3000, "sql_plan")
                plan = parse_json_model(res.text, SQLPlan)
            except LLMOutputError:  # one automatic retry on malformed JSON (counts as the repair attempt)
                d.llm.tracker.repairs += 1
                d.llm.tracker.errors.append("llm:invalid_model_output_retry")
                res = d.llm.complete(prompts.PLANNER_SYSTEM, user_msg + "\nYour previous reply was not valid JSON. Reply with ONE compact JSON object only; SQL on a single line, no markdown.", 3000, "sql_plan")
                plan = parse_json_model(res.text, SQLPlan)
        except LLMError as exc:
            return {"status": "error", "answer": "I couldn't build a query for that question.", "warnings": _warn(state, _tag(exc))}
        if plan.clarification:
            return {"status": "clarification", "answer": plan.clarification, "plan": plan.model_dump(mode="json")}

        repairs = 0
        while True:
            try:
                tpl, result = _run_plan(plan)
                break
            except (SQLRejected, QueryError) as exc:
                code = exc.code if isinstance(exc, SQLRejected) else exc.category
                repairable = isinstance(exc, SQLRejected) or code in REPAIRABLE_EXEC
                d.llm.tracker.errors.append(f"sql:{code}")
                if not repairable or repairs >= d.budget.max_repairs:
                    msg = "The query could not be completed within safety limits." if code in {"timeout", "cost_policy"} else \
                          "I couldn't produce a valid query for that question."
                    return {"status": "error", "answer": msg, "plan": plan.model_dump(mode="json"),
                            "warnings": _warn(state, f"sql_error:{code}")}
                repairs += 1
                d.llm.tracker.repairs += 1
                try:
                    res = d.llm.complete(prompts.REPAIR_SYSTEM, prompts.repair_user(q, schema, tmpl_text, plan.model_dump(mode="json"), code), 3000, "sql_repair")
                    plan = parse_json_model(res.text, SQLPlan)
                except LLMError as e2:
                    return {"status": "error", "answer": "I couldn't produce a valid query for that question.",
                            "warnings": _warn(state, _tag(e2), f"sql_error:{code}")}
                if plan.clarification:
                    return {"status": "clarification", "answer": plan.clarification}

        warnings = _warn(state)
        if result["rows"] and is_empty_aggregate(result["rows"]):
            result["rows"] = []
            warnings.append("No rows matched the requested filters, so no metric could be computed.")
        if plan.expected_columns and not tpl and not set(plan.expected_columns) <= set(result["columns"]):
            warnings.append("Result columns differ from the plan's expected columns.")
        if tpl and tpl.notes:
            warnings.append(tpl.notes)
        if "v_ai_order_weather" in result["views"]:
            warnings.append("Weather covers only orders in areas with unambiguous location matches (about half of all orders); not causal.")
        if result["truncated"]:
            warnings.append(f"Result truncated to {d.budget.max_rows} rows; totals above are aggregates computed before display limiting.")
        for k in ("start_date", "end_date"):
            v = plan.params.get(k)
            if isinstance(v, str) and (v[:10] > "2024-12-31" or v[:10] < "2023-01-01") and plan.template_id:
                warnings.append(f"Requested {k} {v[:10]} is outside the data range ({DATA_START} to {DATA_END}).")
                break
        return {"plan": plan.model_dump(mode="json"), "template_id": plan.template_id,
                "result": {k: result[k] for k in ("columns", "rows", "truncated", "elapsed_ms", "sql", "views")},
                "warnings": warnings}

    def analytics(state: State) -> dict:
        r = state["result"]
        plan = state["plan"]
        rs = {k: r[k] for k in ("columns", "rows", "truncated", "elapsed_ms")}
        title = plan.get("metric") or "Result"
        analysed = d.tools.call("analyze_data", {"result": rs, "template_id": plan.get("template_id"), "title": title, "max_rows": d.budget.max_rows})
        charts = d.tools.call("generate_chart", {"result": rs, "template_id": plan.get("template_id"), "title": title})["charts"]
        facts = analysed["facts"]
        facts["metric"] = plan.get("metric")
        ev = Evidence(kind="sql", id=f"sql:{plan.get('template_id') or 'adhoc'}", summary=f"{plan.get('metric')}: {len(r['rows'])} row(s) from {', '.join(r['views'])}",
                      detail={"rows": len(r["rows"]), "elapsed_ms": r["elapsed_ms"], "date_range": plan.get("date_range"), "sql": r["sql"][:800]})
        upd = {"metrics": analysed["metrics"], "tables": analysed["tables"], "charts": charts, "facts": facts,
               "evidence": list(state.get("evidence", [])) + [ev.model_dump(mode="json")]}
        if not r["rows"]:
            upd["warnings"] = _warn(state, "The query returned no rows for the requested filters.")
        return upd

    def retrieve_docs(state: State) -> dict:
        if d.retriever is None:
            return {"warnings": _warn(state, "Document search is unavailable (index not configured); answer uses SQL results only.")}
        rt = state.get("router", {})
        filters = {k: v for k, v in (rt.get("rag_filters") or {}).items() if v in RAG_FILTER_VALUES.get(k, set())}
        try:
            chunks = d.tools.call("retrieve_documents", {"query": (rt.get("rag_query") or state["question"])[:500], "filters": filters,
                                                         "top_k": min(d.budget.retrieval_top_k, 10)})["chunks"]
        except Exception:
            return {"warnings": _warn(state, "Document search failed; answer uses available SQL results only.")}
        ev = list(state.get("evidence", []))
        for c in chunks:
            ev.append(Evidence(kind="document", id=c["chunk_id"], summary=c["text"][:160], score=c["score"],
                               detail={"source_ref": c["source_ref"], "duplicates_collapsed": c["duplicate_count"]}).model_dump(mode="json"))
        warns = _warn(state, "Retrieved documents are illustrative examples, not counts of all feedback." if chunks else "No relevant documents were found.")
        return {"chunks": chunks, "evidence": ev, "warnings": warns}

    def compose(state: State) -> dict:
        intent = state.get("intent")
        chunks = state.get("chunks", [])
        res = state.get("result")
        facts = state.get("facts", {})
        warnings = list(state.get("warnings", []))
        if intent == "hybrid":
            warnings.append("Associations only: metrics and complaint examples are shown together without implying cause.")
        has_rows = bool(res and res["rows"])
        if intent == "hybrid" and not has_rows:  # the metric half has no data: say so, do not lean on snippets alone
            return {"status": "no_data", "warnings": warnings + ["Related document examples are listed as evidence but cannot answer the metric question."],
                    "answer": "No matching metric data was found for this question, so I can't compare it. Related feedback examples are listed as evidence only."}
        if not has_rows and not chunks:
            return {"status": "no_data", "answer": "No matching data was found for this question.", "warnings": warnings}

        pctx = state.get("plan") or {}
        payload = {"intent": intent, "period": pctx.get("date_range") or (pctx.get("params") or {}) or "not specified",
                   "metric": facts.get("metric"), "columns": facts.get("columns"), "rows": (res["rows"][:20] if res else []),
                   "row_count": facts.get("row_count"), "metrics": state.get("metrics", []), "truncated": facts.get("truncated")}
        fact_values = list(facts.get("values", []))
        plan_ctx = state.get("plan") or {}
        # numbers the user or the query itself introduced (years, dates, limits) are not "invented" figures
        allowed_numbers = {n for c in chunks for n in numbers_in(c["text"])}
        for txt in (state["question"], str(plan_ctx.get("date_range") or ""), json.dumps(plan_ctx.get("params") or {}, default=str)):
            allowed_numbers |= set(numbers_in(txt)) | {float(x) for x in re.findall(r"\d+", txt)}  # incl. date parts like 2024, 10, 1
        draft, follow = None, []
        fix = ""
        for attempt in range(2):  # one automatic rewrite when the first draft fails verification
            try:
                out = d.llm.complete(prompts.COMPOSE_SYSTEM, prompts.compose_user(state["question"], payload, chunks, warnings, d.budget.max_context_chars, fix), 1200, "compose")
                comp = parse_json_model(out.text, ComposeOutput)
                draft, follow = comp.answer, comp.follow_ups
            except LLMError as exc:
                warnings.append(_tag(exc))
                break
            verdict = d.tools.call("verify_results", {"answer": draft, "fact_values": [float(v) for v in fact_values],
                                                      "allowed_citations": [c["chunk_id"] for c in chunks],
                                                      "allow_numbers": sorted(float(x) for x in allowed_numbers)[:500],
                                                      "has_rows": has_rows, "associational": True})
            if verdict["ok"]:
                return {"status": "ok", "answer": draft, "follow_ups": follow, "warnings": warnings}
            fix = ", ".join(verdict["problems"])
            draft = None
        if fix:
            warnings.append("The drafted explanation failed verification (" + fix + "); a deterministic summary is shown instead.")
        if has_rows:
            tpl = TEMPLATE_BY_ID.get((state.get("plan") or {}).get("template_id") or "")
            ans = deterministic_answer(facts.get("metric") or "Result", res["columns"], res["rows"], dict(tpl.units) if tpl else {}, bool(res["truncated"]))
        else:
            ans = "Examples from customer feedback: " + " | ".join(f"[{c['chunk_id']}] {c['text'][:120]}" for c in chunks[:3])
        return {"status": "ok", "answer": ans, "follow_ups": follow, "warnings": warnings}

    def finalize(state: State) -> dict:
        rt = state.get("router", {})
        plan = state.get("plan", {}) or {}
        tr = d.llm.tracker
        usage = UsageInfo(llm_calls=tr.calls, input_tokens=tr.input_tokens, output_tokens=tr.output_tokens, latency_ms=tr.latency_ms,
                          repairs=tr.repairs, error_categories=sorted(set(tr.errors)))
        env = ResponseEnvelope(
            status=state.get("status", "error"), answer=scrub_output(state.get("answer", "")),
            metrics=[Metric(**m) for m in state.get("metrics", [])],
            tables=state.get("tables", []), charts=state.get("charts", []), evidence=state.get("evidence", []),
            warnings=[scrub_output(w) for w in state.get("warnings", [])],
            context=QuestionContext(session_id=state["session_id"], intent=Intent(state.get("intent", "unsupported")),
                                    metric=plan.get("metric") or rt.get("metric"), filters={**(rt.get("filters") or {}), **(plan.get("filters") or {})},
                                    date_range=plan.get("date_range")),
            follow_ups=[scrub_output(f) for f in state.get("follow_ups", [])], usage=usage)
        if env.status in ("ok", "no_data"):
            d.memory.update(state["session_id"], question=state["question"], intent=env.context.intent.value, metric=env.context.metric,
                            filters=env.context.filters, date_range=env.context.date_range)
        return {"envelope": env.model_dump(mode="json")}

    return {"router": router, "plan_sql": plan_sql, "analytics": analytics, "retrieve_docs": retrieve_docs, "compose": compose, "finalize": finalize}


# ---------------------------------------------------------------- graph
def build_graph(deps: AgentDeps, checkpointer=None):
    n = make_nodes(deps)
    g = StateGraph(State)
    for name, fn in n.items():
        g.add_node(name, fn)
    g.add_edge(START, "router")

    def after_router(state: State) -> str:
        if state.get("status") in ("unsupported", "clarification", "error"):
            return "finalize"
        return "retrieve_docs" if state.get("intent") == "rag" else "plan_sql"

    def after_plan(state: State) -> str:
        return "finalize" if state.get("status") in ("clarification", "error") else "analytics"

    def after_analytics(state: State) -> str:
        return "retrieve_docs" if state.get("intent") == "hybrid" else "compose"

    g.add_conditional_edges("router", after_router, ["finalize", "retrieve_docs", "plan_sql"])
    g.add_conditional_edges("plan_sql", after_plan, ["finalize", "analytics"])
    g.add_conditional_edges("analytics", after_analytics, ["retrieve_docs", "compose"])
    g.add_edge("retrieve_docs", "compose")
    g.add_edge("compose", "finalize")
    g.add_edge("finalize", END)
    return g.compile(checkpointer=checkpointer)


def _node_info(node: str, upd: dict) -> str:
    """Short, non-sensitive description of what a node just did (for progress display)."""
    if node == "router":
        return f"intent={upd.get('intent')}" + (f", metric={upd['router'].get('metric')}" if upd.get("router", {}).get("metric") else "")
    if node == "plan_sql":
        pl = upd.get("plan") or {}
        r = upd.get("result") or {}
        how = f"template={pl['template_id']}" if pl.get("template_id") else ("validated free SQL" if pl else upd.get("status", ""))
        return f"{how}" + (f", {len(r.get('rows', []))} row(s) in {r.get('elapsed_ms')} ms" if r else "")
    if node == "analytics":
        return f"{len(upd.get('metrics', []))} metric(s), {len(upd.get('charts', []))} chart spec(s)"
    if node == "retrieve_docs":
        return f"{len(upd.get('chunks', []))} document chunk(s) retrieved"
    if node == "compose":
        return f"status={upd.get('status')} (answer verified against query results)"
    return ""


class DatraAgent:
    """Public entry point. One request = one fresh budget; sessions are isolated by id."""

    def __init__(self, llm: LLM, runner: QueryRunner, retriever=None, budget: Optional[Budget] = None):
        self.llm, self.runner, self.retriever = llm, runner, retriever
        self.budget = budget or Budget()
        self.memory = SessionMemory()
        self.tools = ToolRegistry(ToolContext(runner, retriever, self.budget))
        self.checkpointer = MemorySaver() if MemorySaver is not None else None

    def _prepare(self, question: str, session_id: Optional[str]):
        sid = session_id if session_id and valid_session_id(session_id) else new_session_id()
        tracker = UsageTracker()
        deps = AgentDeps(BudgetedLLM(self.llm, self.budget, tracker), self.runner, self.retriever, self.budget, self.memory, self.tools)
        graph = build_graph(deps, self.checkpointer)
        cfg = {"configurable": {"thread_id": sid}, "recursion_limit": self.budget.max_graph_steps}
        # Every per-question field is reset explicitly: with a checkpointer the thread's previous state is restored,
        # and a stale status/answer/plan from the last turn would otherwise short-circuit this one.
        init: State = {"question": question, "session_id": sid, "memory_ctx": self.memory.context_for(sid),
                       "intent": "", "router": {}, "status": "", "answer": "", "plan": {}, "result": None, "facts": {}, "error": "",
                       "template_id": None, "envelope": None,
                       "warnings": [], "evidence": [], "metrics": [], "tables": [], "charts": [], "chunks": [], "follow_ups": []}
        return graph, cfg, init, tracker

    @staticmethod
    def _failure(tracker: UsageTracker) -> ResponseEnvelope:
        return ResponseEnvelope(status="error", answer="I couldn't complete that request within the allowed limits.",
                                warnings=["graph_error"], usage=UsageInfo(llm_calls=tracker.calls))

    def ask(self, question: str, session_id: Optional[str] = None) -> ResponseEnvelope:
        graph, cfg, init, tracker = self._prepare(question, session_id)
        try:
            out = graph.invoke(init, cfg)
        except Exception:  # graph recursion/limits or unexpected node failure: fail gracefully, no internals leaked
            return self._failure(tracker)
        return ResponseEnvelope.model_validate(out["envelope"])

    def stream(self, question: str, session_id: Optional[str] = None):
        """Same workflow as ask(), yielding progress events as each graph node finishes:
        {"type": "node", "node": str, "info": str} ... then {"type": "final", "envelope": ResponseEnvelope}.
        Only node summaries are streamed (no raw rows, SQL parameters or unverified model text)."""
        graph, cfg, init, tracker = self._prepare(question, session_id)
        envelope = None
        try:
            for chunk in graph.stream(init, cfg, stream_mode="updates"):
                for node, upd in (chunk or {}).items():
                    upd = upd or {}
                    if node == "finalize" and upd.get("envelope"):
                        envelope = ResponseEnvelope.model_validate(upd["envelope"])
                    yield {"type": "node", "node": node, "info": _node_info(node, upd), "calls": tracker.calls,
                           "status": upd.get("status"), "intent": upd.get("intent")}  # coarse, non-sensitive routing facts
        except Exception:
            envelope = None
        yield {"type": "final", "envelope": envelope or self._failure(tracker)}

    def reset_session(self, session_id: str) -> None:
        self.memory.reset(session_id)
        if self.checkpointer is not None:
            try:
                self.checkpointer.delete_thread(session_id)
            except Exception:
                pass
