"""Terminal rendering: progress lines, streamed answer, metrics, tables, ASCII charts, evidence."""
from __future__ import annotations

import os
import sys
import time

_ON = True
_CODES = {"dim": "2", "bold": "1", "green": "32", "yellow": "33", "red": "31", "cyan": "36", "magenta": "35"}
_STATUS_COLOR = {"ok": "green", "no_data": "yellow", "clarification": "cyan", "unsupported": "yellow", "error": "red"}


def init(color: bool = True) -> None:
    global _ON
    _ON = color and sys.stdout.isatty() and not os.getenv("NO_COLOR")
    if _ON and os.name == "nt":
        os.system("")  # enable ANSI escape processing in the Windows console
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass


def c(text: str, *styles: str) -> str:
    if not _ON:
        return text
    return "".join(f"\033[{_CODES[s]}m" for s in styles) + text + "\033[0m"


def node_line(node: str, info: str, elapsed_ms: int, calls: int) -> None:
    print(c(f"  > {node:<14} {info}  [{elapsed_ms} ms, {calls} model call(s)]", "dim"), flush=True)


def stream_text(text: str, delay: float = 0.012) -> None:
    """Print the verified answer progressively (word by word)."""
    words = text.split(" ")
    for i, w in enumerate(words):
        sys.stdout.write(w + (" " if i < len(words) - 1 else ""))
        sys.stdout.flush()
        if delay:
            time.sleep(delay)
    sys.stdout.write("\n")


def _fmt(v) -> str:
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:,.2f}" if abs(v) >= 1000 else f"{v:.4f}".rstrip("0").rstrip(".")
    return str(v)


def _is_num(s: str) -> bool:
    return s.replace(",", "").replace(".", "", 1).lstrip("-").isdigit()


def table(t, max_rows: int = 12) -> None:
    rows = [[_fmt(v) for v in r] for r in t.rows[:max_rows]]
    cols = [str(x) for x in t.columns]
    w = [max([len(cols[i])] + [len(r[i]) for r in rows]) for i in range(len(cols))]
    print(c(f"  {t.title}  ({t.total_rows} row(s){', truncated' if t.truncated else ''})", "bold"))
    print("  " + "  ".join(col.ljust(w[i]) for i, col in enumerate(cols)))
    print("  " + "  ".join("-" * x for x in w))
    for r in rows:
        print("  " + "  ".join(r[i].rjust(w[i]) if _is_num(r[i]) else r[i].ljust(w[i]) for i in range(len(cols))))
    if len(t.rows) > max_rows:
        print(c(f"  ... {len(t.rows) - max_rows} more row(s) not shown", "dim"))


def chart(ch, width: int = 36) -> None:
    unit = f" ({ch.unit})" if ch.unit else ""
    print(c(f"  chart[{ch.kind}] {ch.title}{unit}", "bold"))
    if ch.kind == "kpi":
        return
    if ch.kind == "line":
        blocks = "▁▂▃▄▅▆▇█"
        for s in ch.series[:4]:
            vals = [v for v in s.values if v is not None]
            if not vals:
                continue
            lo, hi = min(vals), max(vals)
            spark = "".join((blocks[0] if hi == lo else blocks[int((v - lo) / (hi - lo) * 7)]) if v is not None else " " for v in s.values)
            print(f"    {s.name[:22]:<22} {spark}  {_fmt(vals[0])} -> {_fmt(vals[-1])}")
        if ch.labels:
            print(c(f"    x: {ch.labels[0]} .. {ch.labels[-1]}", "dim"))
        return
    if ch.series:
        s = ch.series[0]
        top = max([abs(v) for v in s.values if v is not None] or [1]) or 1
        for lab, v in list(zip(ch.labels, s.values))[:12]:
            n = 0 if v is None else int(abs(v) / top * width)
            print(f"    {str(lab)[:22]:<22} {'█' * n} {_fmt(v)}")


def envelope(env, stream: bool = True, show_evidence: bool = True) -> None:
    print()
    print(c(f"[{env.status}]", _STATUS_COLOR.get(env.status, "bold"), "bold"), end=" ")
    if stream:
        stream_text(env.answer)
    else:
        print(env.answer)
    for m in env.metrics[:8]:
        print(f"  {c('metric', 'cyan')} {m.name} = {_fmt(m.value)} {m.unit or ''}")
    for t in env.tables:
        print()
        table(t)
    for ch in env.charts:
        print()
        chart(ch)
    if show_evidence and env.evidence:
        print()
        for e in env.evidence[:6]:
            sc = f" score={e.score:.2f}" if e.score is not None else ""
            print(c(f"  evidence {e.kind}: {e.id}{sc}  {e.summary[:90]}", "dim"))
    for w in env.warnings:
        print(c(f"  ! {w}", "yellow"))
    if env.follow_ups:
        print(c("  follow-ups: " + " | ".join(env.follow_ups), "magenta"))
    u = env.usage
    print(c(f"  usage: {u.llm_calls} model call(s), {u.repairs} repair(s), in={u.input_tokens} out={u.output_tokens} tokens, "
            f"errors={u.error_categories or 'none'}", "dim"))
