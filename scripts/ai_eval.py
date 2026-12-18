"""Offline evaluation on the local sanitized processed data (no database, no credentials, no paid calls).

  python -m scripts.ai_eval            # scripted model, SQLite copy of the v_ai_* views
Writes reports/ai_evaluation.md. Live Haiku evaluation is a separate owner-run step (docs/phase2_runbook.md).
"""
import json

import pandas as pd

from analytics import config
from analytics.config import SPECS
from intelligence.evaluation import report_markdown, run_evaluation
from intelligence.offline import SqliteRunner, build_ai_frames, to_sqlite
from intelligence.rag.documents import feedback_documents, knowledge_documents
from intelligence.rag.embeddings import HashingEmbedder
from intelligence.rag.indexer import index_documents
from intelligence.rag.retrieval import Retriever
from intelligence.rag.vector_store import InMemoryVectorStore
from scripts.run_metrics import load_processed


def main() -> int:
    acc = load_processed()
    if "orders" not in acc:
        print("No processed data. Run: python -m scripts.clean_data")
        return 1
    runner = SqliteRunner(to_sqlite(build_ai_frames(acc)))
    emb, store = HashingEmbedder(), InMemoryVectorStore()
    fb = acc["customer_feedback"]
    docs = feedback_documents(fb.to_dict("records"), "offline-eval") + knowledge_documents(config.ROOT / "knowledge", "offline-eval")
    index_documents(docs, emb, store)
    report = run_evaluation(acc, runner, Retriever(emb, store))
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (config.REPORTS_DIR / "ai_evaluation.md").write_text(report_markdown(report), encoding="utf-8")
    (config.REPORTS_DIR / "ai_evaluation.json").write_text(json.dumps(report["summary"], indent=1), encoding="utf-8")
    s = report["summary"]
    print(f"passed {s['passed']}/{s['total']} | sql-style {s['sql_style_accuracy']} | security {s['security_rejection']}")
    for r in report["results"]:
        if not r["passed"]:
            print("FAIL", r["id"], r["status"], r["detail"])
    return 0 if s["passed"] == s["total"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
