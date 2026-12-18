"""Document construction and chunking for the RAG index.

Only sanitized text is indexed: redacted feedback and reviewed business documents.
Never order_id/customer_id/contact data. Short feedback records stay intact; longer
documents split by section, then by token window (default 400 tokens, 50 overlap).
Tokens are approximated by whitespace-separated words.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from analytics.cleaning import redact_text

CHUNK_TOKENS = 400
OVERLAP_TOKENS = 50
_HEADING = re.compile(r"^(#{1,3})\s+(.*)$", re.M)
_EMAIL_HINT = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_PHONE_HINT = re.compile(r"\+?\d[\d\s().-]{8,}\d")


def looks_like_contact(text: str) -> bool:
    """Email, or a number run with 10+ digits (dates like 2024-01-31 have 8 and pass)."""
    if _EMAIL_HINT.search(text):
        return True
    return any(len(re.sub(r"\D", "", m)) >= 10 for m in _PHONE_HINT.findall(text))


@dataclass(frozen=True)
class Document:
    doc_id: str
    source_type: str  # feedback | definition | schema | report | operations
    title: str
    source_ref: str
    data_version: str
    text: str
    metadata: dict = field(default_factory=dict)

    @property
    def content_hash(self) -> str:
        return sha256(self.text)


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    chunk_index: int
    text: str
    metadata: dict
    source_ref: str
    content_hash: str


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60]


def _windows(words: list, size: int, overlap: int):
    step = max(1, size - overlap)
    for start in range(0, len(words), step):
        yield words[start:start + size]
        if start + size >= len(words):
            break


def chunk_document(doc: Document, max_tokens: int = CHUNK_TOKENS, overlap: int = OVERLAP_TOKENS) -> list:
    """Feedback and heading-less short docs stay whole; others split by section, then by token window. Stable ids: doc_id#index."""
    if looks_like_contact(doc.text):
        raise ValueError(f"{doc.doc_id}: text still looks like it contains contact data; redact before indexing")
    pieces = []  # (section_title, text)
    if len(doc.text.split()) <= max_tokens and (doc.source_type == "feedback" or not _HEADING.search(doc.text)):
        pieces.append((doc.title, doc.text.strip()))  # short records stay intact
    else:
        matches = list(_HEADING.finditer(doc.text))
        if not matches:
            sections = [(doc.title, doc.text)]
        else:
            sections = []
            if matches[0].start() > 0 and doc.text[:matches[0].start()].strip():
                sections.append((doc.title, doc.text[:matches[0].start()]))
            for i, m in enumerate(matches):
                end = matches[i + 1].start() if i + 1 < len(matches) else len(doc.text)
                sections.append((m.group(2).strip(), doc.text[m.end():end]))
        for title, body in sections:
            words = body.split()
            if not words:
                continue
            if len(words) <= max_tokens:
                pieces.append((title, " ".join(words)))
            else:
                for w in _windows(words, max_tokens, overlap):
                    pieces.append((title, " ".join(w)))
    chunks = []
    for i, (section, text) in enumerate(pieces):
        meta = {**doc.metadata, "title": doc.title, "section": section, "source_type": doc.source_type,
                "kind": "feedback" if doc.source_type == "feedback" else "knowledge", "data_version": doc.data_version}
        # the hash covers the text and the filterable labels, so a label change re-indexes the chunk
        label_key = "|".join(str(meta.get(k)) for k in ("kind", "sentiment", "feedback_category", "feedback_topic"))
        chunks.append(Chunk(f"{doc.doc_id}#{i}", doc.doc_id, i, text, meta, doc.source_ref, sha256(text + "\n" + label_key)))
    return chunks


def feedback_documents(rows, data_version: str, source_ref: str = "datra.customer_feedback") -> list:
    """rows: iterable of dicts with feedback_id, feedback_text_redacted, feedback_category, sentiment, rating, feedback_date.

    Empty/missing text is skipped (never fabricated). Text is re-redacted defensively.
    """
    docs = []
    for r in rows:
        enriched = r.get("feedback_text_enriched")
        text = enriched if enriched is not None and str(enriched).strip() and str(enriched) != "nan" else r.get("feedback_text_redacted")
        if text is None or not str(text).strip() or str(text) == "nan":
            continue
        text = redact_text(str(text).strip())
        docs.append(Document(
            doc_id=f"feedback:{int(r['feedback_id'])}", source_type="feedback", title="Customer feedback",
            source_ref=source_ref, data_version=data_version, text=text,
            metadata={"feedback_category": r.get("feedback_category"), "sentiment": r.get("sentiment"),
                      "rating": int(r["rating"]) if r.get("rating") is not None else None,
                      "feedback_date": str(r.get("feedback_date"))[:10],
                      **({"feedback_topic": str(r["feedback_topic"])} if r.get("feedback_topic") not in (None, "") and str(r.get("feedback_topic")) != "nan" else {})}))
    return docs


def knowledge_documents(directory: Path, data_version: str) -> list:
    """Reviewed markdown business documents (definitions, schema notes, caveats)."""
    docs = []
    kinds = {"definition": "definition", "schema": "schema", "report": "report", "operations": "operations"}
    for path in sorted(Path(directory).glob("*.md")):
        text = path.read_text(encoding="utf-8").strip()
        if not text:
            continue
        stype = next((v for k, v in kinds.items() if path.stem.startswith(k)), "definition")
        title = next(iter(_HEADING.findall(text)), ("", path.stem))[1] or path.stem
        docs.append(Document(f"knowledge:{slug(path.stem)}", stype, title, f"knowledge/{path.name}", data_version, text, {}))
    return docs
