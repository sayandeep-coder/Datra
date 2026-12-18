"""Integration with the Phase 2 intelligence engine. The backend never re-implements RAG, SQL or verification: it wraps
`intelligence.graph.DatraAgent` (LangGraph workflow + allowlisted tool registry + Haiku 5.5 adapter) behind a tiny interface.

Thread model: every conversation UUID is its own LangGraph thread / memory session (the UUID hex satisfies the session-id
rule), so switching chats cannot leak context. The graph keeps no durable per-turn state (every turn resets its state), so
no separate checkpoint store is needed: after a server restart the follow-up context (last metric, filters, date range) is
REBUILT from the persisted, verified responses of the last turns, with no LLM call.
"""
from __future__ import annotations

from typing import Iterator, Optional, Protocol


class IntelligenceUnavailable(RuntimeError):
    """Engine cannot start (missing key, disabled, database not ready). The message is already sanitized."""


class IntelligenceService(Protocol):
    def stream(self, question: str, thread_id: str) -> Iterator[dict]: ...
    def prepare_thread(self, thread_id: str, turns: list) -> None: ...
    def reset_thread(self, thread_id: str) -> None: ...
    def ready(self) -> bool: ...


def thread_id_for(conversation_id: str) -> str:
    return str(conversation_id).replace("-", "")


class AgentIntelligence:
    def __init__(self, agent):
        self.agent = agent

    def stream(self, question: str, thread_id: str) -> Iterator[dict]:
        return self.agent.stream(question, thread_id)

    def prepare_thread(self, thread_id: str, turns: list) -> None:
        """Rebuild follow-up memory from persisted turns when this process has none for the thread (restart / new worker)."""
        if self.agent.memory.context_for(thread_id):
            return
        for question, response in turns:
            ctx = (response or {}).get("context") or {}
            self.agent.memory.update(thread_id, question=question, intent=ctx.get("intent") or "sql", metric=ctx.get("metric"),
                                     filters=ctx.get("filters") or {}, date_range=ctx.get("date_range"))

    def reset_thread(self, thread_id: str) -> None:
        self.agent.reset_session(thread_id)

    def ready(self) -> bool:
        return True


def build_live_intelligence() -> AgentIntelligence:
    """Live Haiku 5.5 + Neon. Quiet (no printing); raises IntelligenceUnavailable with a sanitized reason."""
    from database.connection import get_connection, safe_error
    from intelligence.graph import DatraAgent
    from intelligence.llm import AnthropicMessagesClient, LLMError
    from intelligence.settings import Budget, load_model_config
    from intelligence.sql_executor import PgQueryRunner

    try:
        llm = AnthropicMessagesClient(load_model_config())
    except LLMError as exc:
        raise IntelligenceUnavailable({"missing_api_key": "ANTHROPIC_API_KEY is not set", "engine_disabled": "AI engine disabled in config/ai_engine.json"}
                                      .get(exc.category, exc.category)) from None
    budget = Budget()
    runner = PgQueryRunner(lambda: get_connection(env_var="DATABASE_URL"), budget)
    retriever: Optional[object] = None
    try:
        with get_connection(env_var="DATABASE_URL") as conn, conn.cursor() as cur:
            cur.execute("SELECT to_regclass('datra.knowledge_chunks') IS NOT NULL")
            has = cur.fetchone()[0]
            if has:
                cur.execute("SELECT count(*) FROM datra.knowledge_chunks")
                has = cur.fetchone()[0] > 0
        if has:
            from intelligence.rag.embeddings import embedder_for
            from intelligence.rag.retrieval import Retriever
            from intelligence.rag.vector_store import PgVectorStore
            from scripts.index_knowledge import stored_model_name

            emb, _ = embedder_for(stored_model_name())
            retriever = Retriever(emb, PgVectorStore(lambda: get_connection(env_var="DATABASE_URL")), budget.retrieval_top_k)
    except Exception as exc:  # document search is optional: SQL questions still work
        import logging

        logging.getLogger("datra.backend").warning("document search disabled: %s", safe_error(exc))
    return AgentIntelligence(DatraAgent(llm, runner, retriever, budget))
