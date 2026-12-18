"""Start the Datra API locally:  python -m scripts.run_backend [--host 127.0.0.1] [--port 8000]

Single worker on purpose (sessions, rate limits and run handles are per-process). Uvicorn's own access log is disabled
because it prints query strings; the app writes a safe access log (method, path, status, duration, request id) instead.
Behind a TLS reverse proxy add:  --forwarded-allow-ips <proxy-ip>  so client addresses (login throttling) are the real ones.
"""
import argparse
import logging

import uvicorn


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--forwarded-allow-ips", default=None)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    uvicorn.run("backend.main:create_app", factory=True, host=args.host, port=args.port, workers=1, access_log=False,
                proxy_headers=bool(args.forwarded_allow_ips), forwarded_allow_ips=args.forwarded_allow_ips, log_level="info")


if __name__ == "__main__":
    main()
