"""Similarity retrieval with provenance. Results are examples, never counts.

Returns real chunk ids, text, scores and metadata. Exact-duplicate texts are collapsed
(with a duplicate_count, counted within the candidate pool, not the whole corpus) so top-k is not filled by the same sentence repeated.
"""
from __future__ import annotations

from typing import Optional

from .embeddings import Embedder, normalize


class Retriever:
    def __init__(self, embedder: Embedder, store, top_k: int = 6, candidate_factor: int = 50, min_score: float = 0.05):
        self.embedder, self.store = embedder, store
        self.top_k, self.candidate_factor, self.min_score = top_k, candidate_factor, min_score

    def search(self, query: str, k: Optional[int] = None, filters: Optional[dict] = None) -> list:
        k = min(k or self.top_k, 20)
        qv = normalize(self.embedder.embed([query[:500]]))[0]
        # over-fetch: feedback repeats the same sentence hundreds of times, so a small pool would collapse to a single text
        hits = self.store.search(qv, min(k * self.candidate_factor, 500), filters or None)
        out, seen = [], {}
        for chunk, score in hits:
            if score < self.min_score:
                continue
            key = " ".join(chunk.text.lower().split())
            if key in seen:
                seen[key]["duplicate_count"] += 1
                continue
            item = {"chunk_id": chunk.chunk_id, "doc_id": chunk.doc_id, "text": chunk.text, "score": round(float(score), 4),
                    "metadata": chunk.metadata, "source_ref": chunk.source_ref, "duplicate_count": 0}
            seen[key] = item
            out.append(item)
            if len(out) >= k:
                break
        return out
