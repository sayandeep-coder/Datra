"""Interactive terminal client for the Datra intelligence layer (LangGraph agent + SQL + RAG).

  python -m cli                 # offline mode (default): heuristic stand-in model, local data, no credentials
  python -m cli --live          # live mode: Haiku 5.5 + your DATABASE_URL (+ pgvector index)
"""
