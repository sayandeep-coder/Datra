"""Local embeddings (no API key). Sentence Transformers in production, hashing stand-in in tests.

All vectors are L2-normalized so cosine similarity = dot product. Embeddings are cached on
disk by (model, content hash); only new/changed texts are embedded again.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Protocol

import numpy as np

DEFAULT_MODEL = "sentence-transformers/all-MiniLM-L6-v2"


class Embedder(Protocol):
    name: str
    dim: int

    def embed(self, texts: list) -> np.ndarray: ...


def normalize(m: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(m, axis=1, keepdims=True)
    n[n == 0] = 1.0
    return (m / n).astype(np.float32)


class SentenceTransformerEmbedder:
    """Lazy import (torch is heavy). Records the real dimension reported by the model."""

    def __init__(self, model_name: str = DEFAULT_MODEL, batch_size: int = 64):
        from sentence_transformers import SentenceTransformer

        self.name = model_name
        self._model = SentenceTransformer(model_name)
        self.dim = int(self._model.get_sentence_embedding_dimension())
        self.batch_size = batch_size

    def embed(self, texts: list) -> np.ndarray:
        vecs = self._model.encode(texts, batch_size=self.batch_size, convert_to_numpy=True, normalize_embeddings=False,
                                  show_progress_bar=False)
        return normalize(np.asarray(vecs))


class HashingEmbedder:
    """Deterministic bag-of-words hashing embedder for offline tests (not for production)."""

    name = "test-hashing-embedder"

    def __init__(self, dim: int = 384):
        self.dim = dim

    def embed(self, texts: list) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, t in enumerate(texts):
            for tok in re.findall(r"[a-z0-9]+", t.lower()):
                h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
                out[i, h % self.dim] += 1.0
        return normalize(out)


class EmbeddingCache:
    """Disk cache keyed by model + content hash: <dir>/<model-slug>/<hash>.npy."""

    def __init__(self, directory: Path, model_name: str):
        slug = re.sub(r"[^A-Za-z0-9_.-]+", "_", model_name)
        self.dir = Path(directory) / slug
        self.dir.mkdir(parents=True, exist_ok=True)

    def get(self, content_hash: str):
        p = self.dir / f"{content_hash}.npy"
        return np.load(p) if p.is_file() else None

    def put(self, content_hash: str, vec: np.ndarray) -> None:
        np.save(self.dir / f"{content_hash}.npy", vec.astype(np.float32))


def embed_with_cache(embedder: Embedder, texts: list, hashes: list, cache: EmbeddingCache | None) -> tuple:
    """Return (matrix, n_computed). Cached vectors are reused; identical content (same hash) is embedded once."""
    vecs: dict = {}
    todo: dict = {}  # hash -> text, first occurrence only
    for t, h in zip(texts, hashes):
        if h in vecs or h in todo:
            continue
        cached = cache.get(h) if cache else None
        if cached is not None and cached.shape[0] == embedder.dim:
            vecs[h] = cached
        else:
            todo[h] = t
    if todo:
        keys = list(todo)
        computed = embedder.embed([todo[k] for k in keys])
        for k, v in zip(keys, computed):
            vecs[k] = v
            if cache:
                cache.put(k, v)
    out = [vecs[h] for h in hashes]
    return (np.vstack(out) if out else np.zeros((0, embedder.dim), dtype=np.float32)), len(todo)


_STOP = frozenset("a an and are as at be been but by for from had has have i in is it its me my of on or our so that the their this to was were with you your".split())
LEXICAL_NAME = "lexical-hash-384-v1"


class LexicalEmbedder:
    """Production fallback when torch/sentence-transformers cannot run (e.g. blocked by an OS policy).

    Signed feature hashing of unigrams + bigrams with sublinear tf, L2-normalized. Matches on shared WORDS, not meaning
    (no synonyms), so retrieval quality is lower than a sentence-embedding model. Deterministic, local, no network."""

    name = LEXICAL_NAME

    def __init__(self, dim: int = 384):
        self.dim = dim

    def _features(self, text: str):
        toks = [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in _STOP]
        for t in toks:
            yield t
        for a, b in zip(toks, toks[1:]):
            yield a + "_" + b

    def embed(self, texts: list) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, t in enumerate(texts):
            counts: dict = {}
            for f in self._features(t):
                counts[f] = counts.get(f, 0) + 1
            for f, n in counts.items():
                h = int(hashlib.md5(f.encode()).hexdigest(), 16)
                out[i, h % self.dim] += (1.0 if (h >> 100) & 1 else -1.0) * (1.0 + np.log(n))
        return normalize(out)


def embedder_for(name: str | None = None):
    """Return the embedder that matches an index's recorded model name; with None, prefer sentence-transformers and
    fall back to the lexical embedder. Returns (embedder, note) where note explains a fallback (or '')."""
    if name == LEXICAL_NAME:
        return LexicalEmbedder(), ""
    try:
        return SentenceTransformerEmbedder(name or DEFAULT_MODEL), ""
    except Exception as exc:  # ImportError, blocked DLL (OSError), model download failure
        if name and name != DEFAULT_MODEL:
            raise
        return LexicalEmbedder(), f"sentence-transformers unavailable ({type(exc).__name__}); using the lexical keyword embedder (lower quality, no synonyms)"
