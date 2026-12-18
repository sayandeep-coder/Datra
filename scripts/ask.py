"""Owner-run terminal demo: ask Datra a question (live Haiku + read-only database role).

  python -m scripts.ask "What was the average delivery time in October 2024?"
  python -m scripts.ask --chat                  # multi-turn session with memory
  python -m scripts.ask "..." --json            # print the full response envelope as JSON
Needs ANTHROPIC_API_KEY and DATABASE_URL (read-only role) in your local .env. Each question is budget-limited.
"""
import argparse

from database.connection import get_connection, safe_error
from intelligence.graph import DatraAgent
from intelligence.llm import AnthropicMessagesClient, LLMError
from intelligence.settings import Budget, load_model_config
from intelligence.sql_executor import PgQueryRunner


def build_agent(use_rag: bool = True) -> DatraAgent:
    llm = AnthropicMessagesClient(load_model_config())
    budget = Budget()
    runner = PgQueryRunner(lambda: get_connection(env_var="DATABASE_URL"), budget)
    retriever = None
    if use_rag:
        from intelligence.rag.embeddings import embedder_for
        from intelligence.rag.retrieval import Retriever
        from intelligence.rag.vector_store import PgVectorStore
        from scripts.index_knowledge import stored_model_name

        retriever = Retriever(embedder_for(stored_model_name())[0], PgVectorStore(lambda: get_connection(env_var="DATABASE_URL")), budget.retrieval_top_k)
    return DatraAgent(llm, runner, retriever, budget)


def show(env, as_json: bool) -> None:
    if as_json:
        print(env.model_dump_json(indent=2))
        return
    print(f"[{env.status}] {env.answer}")
    for m in env.metrics[:6]:
        print(f"  metric {m.name} = {m.value} {m.unit or ''}")
    for c in env.charts:
        print(f"  chart: {c.kind} - {c.title}")
    for w in env.warnings:
        print(f"  warning: {w}")
    u = env.usage
    print(f"  usage: llm_calls={u.llm_calls} in={u.input_tokens} out={u.output_tokens} latency_ms={u.latency_ms} errors={u.error_categories}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("question", nargs="?")
    ap.add_argument("--chat", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-rag", action="store_true", help="skip document search (SQL questions only)")
    ap.add_argument("--session", default=None)
    args = ap.parse_args(argv)
    try:
        agent = build_agent(not args.no_rag)
    except LLMError as exc:
        print(f"CONFIG: {exc.category}")
        return 1
    except Exception as exc:
        print(f"FAILED: {safe_error(exc)}")
        return 1
    session = args.session
    if args.question:
        show(agent.ask(args.question, session), args.json)
        return 0
    if args.chat:
        print("Type a question (empty line to quit).")
        while True:
            q = input("you> ").strip()
            if not q:
                return 0
            env = agent.ask(q, session)
            session = env.context.session_id if env.context else session
            show(env, args.json)
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
