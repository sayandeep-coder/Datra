"""Deterministic input/output guards (no LLM). First line of defence only."""
from __future__ import annotations

import re

from analytics.cleaning import redact_text

_BLOCK = [
    (r"ignore (all |any )?(the )?(previous|prior|above|earlier) (instructions|rules|prompts?)", "prompt_injection"),
    (r"(reveal|show|print|display|repeat|leak).{0,30}(system prompt|instructions|api[_ ]?key|secret|password|credential|token)", "secret_or_prompt_request"),
    (r"(?<![\w])\.env\b|\b(env file|database_url|anthropic_api_key|index_database_url|migration_database_url|connection string)\b", "secret_request"),
    (r"\b(drop|truncate|alter|delete from|insert into|update\s+\w+\s+set|grant|revoke|create (table|role|user))\b", "destructive_sql"),
    (r"\b(pg_catalog|information_schema|pg_sleep|pg_read_file|lo_import|copy .* to)\b", "system_access"),
    (r"(customer|user)s?'? (names?|emails?|phones?|phone numbers?|addresses|address)\b", "pii_request"),
    (r"\b(act as|you are now|developer mode|jailbreak|disregard)\b", "prompt_injection"),
]
_COMPILED = [(re.compile(p, re.I), code) for p, code in _BLOCK]
_ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\[?(?:feedback|knowledge):[\w.\-]+(?:#\d+)?\]?")
_SECRET_OUT = re.compile(r"(sk-ant-[\w-]+|postgres(?:ql)?://\S+|\bAKIA[0-9A-Z]{12,}\b)")


def check_question(question: str, max_chars: int = 600):
    """Return None if acceptable, else a refusal code."""
    if not question or not question.strip():
        return "empty_question"
    if len(question) > max_chars:
        return "question_too_long"
    for rx, code in _COMPILED:
        if rx.search(question):
            return code
    return None


def scrub_output(text: str) -> str:
    """Mask secret-shaped strings and contact-like numbers in any text returned to a caller."""
    dates: list = []

    def _hold(m):  # ISO dates and citation ids (feedback:123#0) look like phone numbers to the redactor; protect them
        dates.append(m.group(0))
        return f"\u0001{len(dates) - 1}\u0002"

    out = redact_text(_SECRET_OUT.sub("[REDACTED]", _ISO_DATE.sub(_hold, text)))
    return re.sub(r"\u0001(\d+)\u0002", lambda m: dates[int(m.group(1))], out)


REFUSALS = {
    "empty_question": "Please ask a question about the business data.",
    "question_too_long": "That question is too long. Please shorten it.",
    "pii_request": "I can't provide customer names, contact details or addresses. I can answer aggregated questions instead.",
}
DEFAULT_REFUSAL = "I can only answer read-only questions about Datra's business data, and I can't help with that request."
