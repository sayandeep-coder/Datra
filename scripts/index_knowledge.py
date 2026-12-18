"""Owner-run: build/refresh the document RAG index (idempotent; only new/changed chunks are embedded).

  python -m scripts.index_knowledge --dry-run --source csv      # counts only: no model, no database
  python -m scripts.index_knowledge --check-model               # loads the embedding model, prints name + real dimension
  python -m scripts.index_knowledge --source db                 # index (writer role: INDEX_DATABASE_URL)
  python -m scripts.index_knowledge --benchmark                 # retrieval latency with the read-only role (DATABASE_URL)

Sources: reviewed markdown in knowledge/ plus redacted feedback text. Empty sources are reported, never invented.
No API key is used: embeddings run locally (sentence-transformers).
"""
import argparse
import json
import statistics
import time

import pandas as pd

from analytics import config
from database.connection import get_connection, safe_error
from intelligence.rag.documents import chunk_document, feedback_documents, knowledge_documents, sha256
from intelligence.rag.embeddings import EmbeddingCache, embedder_for

EXPECTED_DIM = 384  # must match database/migrations/007_pgvector.sql


def data_version() -> str:
    m = config.PROCESSED_DIR / "_manifest.json"
    return "p1-" + sha256(m.read_text(encoding="utf-8"))[:10] if m.is_file() else "unversioned"


def stored_model_name():
    """Embedding model recorded in the index (queries must use the same one)."""
    with get_connection(env_var="DATABASE_URL") as conn, conn.cursor() as cur:
        cur.execute("SELECT embedding_model FROM datra.knowledge_chunks GROUP BY 1 ORDER BY count(*) DESC LIMIT 1")
        row = cur.fetchone()
    return row[0] if row else None


def feedback_rows(source: str) -> list:
    if source == "csv":
        path = config.PROCESSED_DIR / "customer_feedback.csv"
        return pd.read_csv(path).to_dict("records") if path.is_file() else []
    with get_connection(env_var="INDEX_DATABASE_URL", fallback="MIGRATION_DATABASE_URL") as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM information_schema.columns WHERE table_schema='datra' AND table_name='customer_feedback' AND column_name='feedback_text_enriched'")
        extra = ", feedback_text_enriched, feedback_topic" if cur.fetchone()[0] else ""
        cur.execute(f"SELECT feedback_id, feedback_text_redacted, feedback_category, sentiment, rating, feedback_date{extra} FROM datra.customer_feedback")
        cols = [d.name for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", choices=["db", "csv"], default="db")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--check-model", action="store_true")
    ap.add_argument("--benchmark", action="store_true")
    ap.add_argument("--model", default=None, help="embedding model (default: sentence-transformers if it runs, else the lexical fallback)")
    ap.add_argument("--limit", type=int, default=None, help="index only the first N feedback rows (small first run)")
    args = ap.parse_args(argv)

    if args.check_model:
        emb, note = embedder_for(args.model)
        if note:
            print("NOTE:", note)
        v = emb.embed(["Delivery was late.", "The order arrived late.", "Great prices."])
        print(f"model={emb.name} dim={emb.dim} (migration expects {EXPECTED_DIM}) "
              f"sim(late,late)={float(v[0] @ v[1]):.3f} sim(late,prices)={float(v[0] @ v[2]):.3f}")
        return 0 if emb.dim == EXPECTED_DIM else 2

    if args.benchmark:
        from intelligence.rag.retrieval import Retriever
        from intelligence.rag.vector_store import PgVectorStore

        store = PgVectorStore(lambda: get_connection(env_var="DATABASE_URL"))
        emb, _ = embedder_for(stored_model_name())
        r = Retriever(emb, store)
        qs = ["late delivery", "damaged product", "poor packaging", "customer service not helpful", "great prices", "how is on-time rate defined"]
        times = []
        try:
            n = store.count()
            for q in qs * 3:
                t0 = time.perf_counter()
                r.search(q)
                times.append((time.perf_counter() - t0) * 1000)
        except Exception as exc:
            print(f"FAILED: {safe_error(exc)}")
            return 1
        print(f"chunks={n}; search latency ms median={statistics.median(times):.1f} max={max(times):.1f} "
              f"(includes query embedding). Add an ANN index only if this is too slow at your scale.")
        return 0

    version = data_version()
    try:
        fb = feedback_rows(args.source)
    except Exception as exc:
        print(f"FAILED reading feedback: {safe_error(exc)}")
        return 1
    if args.limit:
        fb = fb[: args.limit]
    docs = knowledge_documents(config.ROOT / "knowledge", version) + feedback_documents(fb, version)
    chunks = [c for d in docs for c in chunk_document(d)]
    distinct = len({c.content_hash for c in chunks})
    print(f"documents={len(docs)} (feedback rows read={len(fb)}) chunks={len(chunks)} distinct_texts={distinct} data_version={version}")
    if not fb:
        print("NOTE: no feedback rows were available; indexing business documents only.")
    if args.dry_run:
        print("Dry run: nothing embedded or written.")
        return 0

    from intelligence.rag.indexer import index_documents
    from intelligence.rag.vector_store import PgVectorStore

    emb, note = embedder_for(args.model)
    if note:
        print("NOTE:", note)
    if emb.dim != EXPECTED_DIM:
        print(f"ABORT: model dimension {emb.dim} != {EXPECTED_DIM} in migration 007; add a new migration first.")
        return 2
    cache = EmbeddingCache(config.SUPPLEMENTARY_DIR / "embedding_cache", emb.name)
    store = PgVectorStore(lambda: get_connection(env_var="INDEX_DATABASE_URL", fallback="MIGRATION_DATABASE_URL"))
    try:
        report = index_documents(docs, emb, store, cache, progress=lambda a, b: print(f"  indexed {a}/{b} chunks", flush=True))
    except Exception as exc:
        print(f"FAILED: {safe_error(exc)}")
        return 1
    print(json.dumps(report.as_dict()), f"| model={emb.name} dim={emb.dim}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
