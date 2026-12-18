"""Idempotent indexing: build chunks, skip unchanged hashes, embed and upsert the rest."""
from __future__ import annotations

from dataclasses import dataclass

from .documents import Document, chunk_document
from .embeddings import Embedder, EmbeddingCache, embed_with_cache


@dataclass
class IndexReport:
    documents: int = 0
    chunks: int = 0
    new: int = 0
    changed: int = 0
    unchanged: int = 0
    embedded: int = 0  # vectors computed (cache hits excluded)

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def index_documents(docs: list, embedder: Embedder, store, cache: EmbeddingCache | None = None, batch_size: int = 500, progress=None) -> IndexReport:
    rep = IndexReport(documents=len(docs))
    all_chunks = []
    for d in docs:
        all_chunks.extend((d, c) for c in chunk_document(d))
    rep.chunks = len(all_chunks)
    for start in range(0, len(all_chunks), batch_size):
        batch = all_chunks[start:start + batch_size]
        existing = store.existing_hashes([c.chunk_id for _, c in batch])
        todo = []
        for d, c in batch:
            if c.chunk_id not in existing:
                rep.new += 1
                todo.append((d, c))
            elif existing[c.chunk_id] != c.content_hash:
                rep.changed += 1
                todo.append((d, c))
            else:
                rep.unchanged += 1
        if not todo:
            continue
        mat, computed = embed_with_cache(embedder, [c.text for _, c in todo], [c.content_hash for _, c in todo], cache)
        rep.embedded += computed
        docs_touched = {d.doc_id: d for d, _ in todo}
        store.upsert(list(docs_touched.values()), [c for _, c in todo], mat, embedder.name)
        if progress:
            progress(min(start + batch_size, len(all_chunks)), len(all_chunks))
    return rep
