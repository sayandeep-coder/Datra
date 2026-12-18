"""Vector storage: in-memory (tests/offline) and PostgreSQL pgvector (owner-run / reader).

Writes use the explicitly approved writer connection (INDEX_DATABASE_URL); similarity
search uses the read-only role. All values are bound parameters.
"""
from __future__ import annotations

import json
from typing import Callable, Optional, Protocol

import numpy as np

from .documents import Chunk, Document


class VectorStore(Protocol):
    def existing_hashes(self, chunk_ids: list) -> dict: ...
    def upsert(self, docs: list, chunks: list, embeddings: np.ndarray, model_name: str) -> None: ...
    def search(self, query_vec: np.ndarray, k: int, filters: Optional[dict] = None) -> list: ...
    def count(self) -> int: ...


def _match(meta: dict, filters: Optional[dict]) -> bool:
    return all(meta.get(k) == v for k, v in (filters or {}).items())


class InMemoryVectorStore:
    def __init__(self):
        self.chunks: dict = {}
        self.vecs: dict = {}
        self.docs: dict = {}

    def existing_hashes(self, chunk_ids: list) -> dict:
        return {cid: self.chunks[cid].content_hash for cid in chunk_ids if cid in self.chunks}

    def upsert(self, docs: list, chunks: list, embeddings: np.ndarray, model_name: str) -> None:
        for d in docs:
            self.docs[d.doc_id] = d
        for c, v in zip(chunks, embeddings):
            self.chunks[c.chunk_id] = c
            self.vecs[c.chunk_id] = v

    def search(self, query_vec: np.ndarray, k: int, filters: Optional[dict] = None) -> list:
        ids = [cid for cid, c in self.chunks.items() if _match(c.metadata, filters)]
        if not ids:
            return []
        mat = np.vstack([self.vecs[i] for i in ids])
        scores = mat @ query_vec
        order = np.argsort(-scores)[:k]
        return [(self.chunks[ids[i]], float(scores[i])) for i in order]

    def count(self) -> int:
        return len(self.chunks)


class PgVectorStore:
    """`connect` returns a psycopg connection (writer for upsert, reader for search)."""

    def __init__(self, connect: Callable, schema: str = "datra"):
        self.connect, self.schema = connect, schema

    def _register(self, conn):
        from pgvector.psycopg import register_vector

        register_vector(conn)

    def existing_hashes(self, chunk_ids: list) -> dict:
        if not chunk_ids:
            return {}
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(f"SELECT chunk_id, content_hash FROM {self.schema}.knowledge_chunks WHERE chunk_id = ANY(%s)", (chunk_ids,))
            return dict(cur.fetchall())

    def upsert(self, docs: list, chunks: list, embeddings: np.ndarray, model_name: str) -> None:
        with self.connect() as conn:
            self._register(conn)
            with conn.cursor() as cur:
                # executemany uses psycopg's pipeline mode: batched round trips instead of one per row
                cur.executemany(
                    f"INSERT INTO {self.schema}.knowledge_documents (doc_id, source_type, title, source_ref, data_version, content_hash, metadata) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb) ON CONFLICT (doc_id) DO UPDATE SET source_type=EXCLUDED.source_type, "
                    "title=EXCLUDED.title, source_ref=EXCLUDED.source_ref, data_version=EXCLUDED.data_version, "
                    "content_hash=EXCLUDED.content_hash, metadata=EXCLUDED.metadata, updated_at=now()",
                    [(d.doc_id, d.source_type, d.title, d.source_ref, d.data_version, d.content_hash, json.dumps(d.metadata)) for d in docs])
                cur.executemany(
                    f"INSERT INTO {self.schema}.knowledge_chunks (chunk_id, doc_id, chunk_index, chunk_text, metadata, content_hash, source_ref, embedding_model, embedding) "
                    "VALUES (%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s) ON CONFLICT (chunk_id) DO UPDATE SET chunk_text=EXCLUDED.chunk_text, "
                    "metadata=EXCLUDED.metadata, content_hash=EXCLUDED.content_hash, source_ref=EXCLUDED.source_ref, "
                    "embedding_model=EXCLUDED.embedding_model, embedding=EXCLUDED.embedding, updated_at=now()",
                    [(c.chunk_id, c.doc_id, c.chunk_index, c.text, json.dumps(c.metadata), c.content_hash, c.source_ref, model_name, v)
                     for c, v in zip(chunks, embeddings)])

    def search(self, query_vec: np.ndarray, k: int, filters: Optional[dict] = None) -> list:
        with self.connect() as conn:
            self._register(conn)
            conn.read_only = True
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT chunk_id, doc_id, chunk_index, chunk_text, metadata, content_hash, source_ref, 1 - (embedding <=> %s) AS score "
                    f"FROM {self.schema}.knowledge_chunks WHERE metadata @> %s::jsonb ORDER BY embedding <=> %s LIMIT %s",
                    (query_vec, json.dumps(filters or {}), query_vec, int(k)))
                rows = cur.fetchall()
        return [(Chunk(r[0], r[1], r[2], r[3], r[4], r[6], r[5]), float(r[7])) for r in rows]

    def count(self) -> int:
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(f"SELECT count(*) FROM {self.schema}.knowledge_chunks")
            return int(cur.fetchone()[0])
