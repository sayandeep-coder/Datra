/**
 * Same-origin streaming proxy to the FastAPI backend. Only /api/v1/* and /health/* are forwarded.
 * The backend origin (BACKEND_URL) is read on the server and never reaches the browser. The session cookie, CSRF header and
 * Origin are passed through unchanged, and the response body is streamed (no buffering) so SSE works.
 */
import type { NextRequest } from "next/server";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const BACKEND = (process.env.BACKEND_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");
const FORWARD_REQ = ["cookie", "content-type", "accept", "x-csrf-token", "origin", "x-request-id", "user-agent"];
const SKIP_RES = new Set(["content-encoding", "content-length", "transfer-encoding", "connection", "keep-alive", "set-cookie"]);

function target(path: string[], search: string): string | null {
  if (path[0] === "v1") return `${BACKEND}/api/${path.join("/")}${search}`;
  if (path[0] === "health" && path.length === 2) return `${BACKEND}/health/${path[1]}`;
  return null;
}

async function proxy(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }): Promise<Response> {
  const { path } = await ctx.params;
  const url = target(path, req.nextUrl.search);
  if (!url || path.some((p) => p === ".." || p === ".")) {
    return Response.json({ error: { code: "not_found", message: "Not found." } }, { status: 404 });
  }
  const headers = new Headers();
  for (const h of FORWARD_REQ) {
    const v = req.headers.get(h);
    if (v) headers.set(h, v);
  }
  const hasBody = req.method !== "GET" && req.method !== "HEAD";
  let upstream: Response;
  try {
    upstream = await fetch(url, {
      method: req.method,
      headers,
      body: hasBody ? req.body : undefined,
      // @ts-expect-error Node fetch requires duplex when streaming a request body
      duplex: hasBody ? "half" : undefined,
      signal: req.signal, // browser disconnect -> upstream disconnect (the backend then cancels the run)
      redirect: "manual",
      cache: "no-store",
    });
  } catch {
    return Response.json({ error: { code: "backend_unreachable", message: "The Datra backend is not reachable." } }, { status: 502 });
  }
  const out = new Headers();
  upstream.headers.forEach((v, k) => {
    if (!SKIP_RES.has(k.toLowerCase())) out.set(k, v);
  });
  for (const c of upstream.headers.getSetCookie()) out.append("set-cookie", c);
  out.set("cache-control", "no-store, no-transform");
  return new Response(upstream.body, { status: upstream.status, headers: out });
}

export { proxy as GET, proxy as POST, proxy as PATCH, proxy as DELETE };
