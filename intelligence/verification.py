"""Deterministic verification of the model's drafted answer against tool outputs.

Checks: every number in the answer is traceable to SQL/analytics facts, citations
reference retrieved sources, causal language is not used for associations, and the
answer is not empty when data is missing. On failure the caller falls back to a
deterministic answer built from facts.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_NUM = re.compile(r"(?<![\w.])-?\d[\d,]*\.?\d*(?:%)?")
_CITE = re.compile(r"\[([A-Za-z0-9:_#\-]+)\]")
_CAUSAL = re.compile(r"\b(because|caused by|causes|caused|due to|as a result of|leads to|led to|resulting from|drove|driven by)\b", re.I)
_DATE_LIKE = re.compile(r"\b\d{4}-\d{2}(?:-\d{2})?\b")


@dataclass
class Verdict:
    ok: bool
    problems: list = field(default_factory=list)


def _tolerant_match(x: float, facts: list) -> bool:
    for f in facts:
        f = float(f)
        if abs(x - f) <= max(0.006, abs(f) * 0.006):  # rounding tolerance
            return True
        if abs(f) > 0 and abs(x - f * 100) <= max(0.06, abs(f) * 100 * 0.006):  # ratio shown as percent
            return True
        if abs(x - f / 1000) <= max(0.06, abs(f) / 1000 * 0.01) or abs(x - f / 1_000_000) <= max(0.006, abs(f) / 1e6 * 0.01):
            return True  # shown as K / M
    return False


def numbers_in(text: str) -> list:
    text = _DATE_LIKE.sub(" ", text)
    text = _CITE.sub(" ", text)
    out = []
    for tok in _NUM.findall(text):
        t = tok.rstrip("%").replace(",", "")
        try:
            out.append(float(t))
        except ValueError:
            continue
    return out


def verify_answer(answer: str, facts_values: list, allowed_citations: set, *, allow_numbers: set | None = None,
                  needs_data: bool = True, has_rows: bool = True, associational: bool = False) -> Verdict:
    problems = []
    if not answer.strip():
        problems.append("empty_answer")
    allow = set(allow_numbers or set())
    for x in numbers_in(answer):
        if x in allow or (x == int(x) and 0 <= x <= 12):  # small counts like "top 5", list sizes
            continue
        if not _tolerant_match(x, facts_values):
            problems.append(f"untraced_number:{x:g}")
            break
    for c in _CITE.findall(answer):
        if c not in allowed_citations:
            problems.append(f"unknown_citation:{c}")
            break
    if associational and _CAUSAL.search(answer):
        problems.append("causal_language")
    return Verdict(ok=not problems, problems=problems)


_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")


_WORDS = {"avg": "average", "pct": "percent", "inr": "(INR)", "num": "number", "qty": "quantity"}


def _label(col: str) -> str:
    return " ".join(_WORDS.get(w, w) for w in str(col).replace("_", " ").strip().lower().split())


def _nice(v, col: str = "") -> str:
    """Reader-friendly value: ISO dates become 'March 2023' (monthly) or '5 March 2023', numbers are trimmed."""
    m = _ISO.match(v) if isinstance(v, str) else None
    if m and 1 <= int(m.group(2)) <= 12:
        month = _MONTHS[int(m.group(2)) - 1]
        monthly = "month" in col.lower() or m.group(3) == "01"
        return f"{month} {m.group(1)}" if monthly else f"{int(m.group(3))} {month} {m.group(1)}"
    return _fmt(v)


def _describe(columns: list, row: list, units: dict) -> str:
    head = _nice(row[0], columns[0])
    rest = [f"{_label(c)} {_nice(v, c)}{(' ' + units[c]) if units.get(c) and units[c] not in ('ratio', '1-5') else ''}" for c, v in zip(columns[1:], row[1:])]
    return f"{head} ({', '.join(rest)})" if rest else head


def deterministic_answer(metric: str, columns: list, rows: list, units: dict, truncated: bool = False) -> str:
    """Plain-English summary built only from the returned data (used when the model's draft fails verification)."""
    if not rows:
        return "No matching data was found for this question."
    topic = (metric or "your question").strip()
    if len(rows) == 1:
        parts = [f"{_label(c)} is {_nice(v, c)}{(' ' + units[c]) if units.get(c) and units[c] not in ('ratio', '1-5') else ''}" for c, v in zip(columns, rows[0])]
        return f"For {topic}, " + "; ".join(parts) + "."
    n = len(rows)
    shown = f" (showing the first {n})" if truncated else ""
    return (f"Here are the results for {topic}. I found {n} entries{shown}, starting with {_describe(columns, rows[0], units)} "
            f"and ending with {_describe(columns, rows[-1], units)}. The full details are in the table and chart below.")


def _fmt(v) -> str:
    if isinstance(v, float):
        return f"{v:,.4f}".rstrip("0").rstrip(".")
    return str(v)
