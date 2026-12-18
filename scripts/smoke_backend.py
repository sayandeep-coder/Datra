"""OWNER-RUN live smoke test of the running API (one small PAID Haiku 5.5 question + persistence checks).

    1) terminal A:  python -m scripts.run_backend
    2) terminal B:  python -m scripts.smoke_backend [--base http://127.0.0.1:8000] [--question "..."]

It asks for the admin password with hidden input, never prints it, the session cookie or the CSRF token, and prints only
event names, counts and the final status. Claude does not run this script (it needs credentials and makes a paid call).
"""
import argparse
import getpass
import json
import sys
import uuid

import requests


def sse_events(resp):
    name = None
    for raw in resp.iter_lines(decode_unicode=True):
        if raw is None:
            continue
        if raw.startswith("event: "):
            name = raw[7:]
        elif raw.startswith("data: "):
            yield name, json.loads(raw[6:])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--origin", default="http://localhost:3000")
    ap.add_argument("--question", default="What was the average delivery time in October 2024?")
    args = ap.parse_args()
    s = requests.Session()
    hdr = {"Origin": args.origin}
    ok = True

    def check(label: str, cond: bool, extra: str = "") -> None:
        nonlocal ok
        ok &= bool(cond)
        print(("PASS " if cond else "FAIL ") + label + (f"  ({extra})" if extra else ""))

    r = s.get(f"{args.base}/health/ready")
    check("health/ready", r.status_code == 200, f"{r.status_code} {r.json().get('status')}")
    r = s.post(f"{args.base}/api/v1/auth/login", json={"password": getpass.getpass("Admin password: ")}, headers=hdr)
    check("login", r.status_code == 200, str(r.status_code))
    if r.status_code != 200:
        return 1
    hdr["X-CSRF-Token"] = r.json()["csrf_token"]
    check("anonymous access refused", requests.get(f"{args.base}/api/v1/conversations").status_code == 401)

    cid = s.post(f"{args.base}/api/v1/conversations", json={}, headers=hdr).json()["id"]
    key = str(uuid.uuid4())
    names = []
    with s.post(f"{args.base}/api/v1/conversations/{cid}/messages/stream", json={"message": args.question, "client_request_id": key},
                headers=hdr, stream=True) as resp:
        check("stream content-type", resp.headers.get("content-type", "").startswith("text/event-stream"))
        final = None
        for name, payload in sse_events(resp):
            names.append(name)
            if name in ("run.completed", "run.error", "run.cancelled"):
                final = (name, payload)
    check("event order", names[0] == "run.started" and names[-1] == "run.completed", " > ".join(dict.fromkeys(names)))
    check("exactly one terminal event", sum(n.startswith("run.") and n != "run.started" for n in names) == 1)
    if final and final[0] == "run.completed":
        env = final[1]["data"]["response"]
        print(f"     status={env['status']} charts={len(env['charts'])} tables={len(env['tables'])} metrics={len(env['metrics'])} "
              f"llm_calls={env['usage']['llm_calls']} tokens_in={env['usage']['input_tokens']} out={env['usage']['output_tokens']}")
    r = s.post(f"{args.base}/api/v1/conversations/{cid}/messages/stream", json={"message": args.question, "client_request_id": key}, headers=hdr)
    check("repeated client_request_id: no new paid run", r.status_code == 200 and r.headers["content-type"].startswith("application/json"), r.json().get("status", ""))
    msgs = s.get(f"{args.base}/api/v1/conversations/{cid}/messages").json()["items"]
    check("transcript restored from PostgreSQL", [m["role"] for m in msgs] == ["user", "assistant"] and msgs[1]["status"] == "complete")
    rows = s.get(f"{args.base}/api/v1/conversations").json()["items"]
    check("sidebar lists the chat with an auto title", any(c["id"] == cid and c["title"] != "New chat" for c in rows))
    s.delete(f"{args.base}/api/v1/conversations/{cid}?confirm=true", headers=hdr)
    s.post(f"{args.base}/api/v1/auth/logout", headers=hdr)
    check("logout revokes the session", s.get(f"{args.base}/api/v1/conversations").status_code == 401)
    print("ALL CHECKS PASSED" if ok else "SOME CHECKS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
