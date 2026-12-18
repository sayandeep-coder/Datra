import { afterEach, describe, expect, it, vi } from "vitest";
import { streamMessage } from "@/lib/stream";
import { setCsrf, ApiError } from "@/lib/api";
import type { StreamEvent } from "@/types/api";

const enc = new TextEncoder();
const frame = (event: string, seq: number, data: object) => `event: ${event}\nid: ${seq}\ndata: ${JSON.stringify({ seq, event, run_id: "r1", data })}\n\n`;
const sse = (...parts: string[]) =>
  new Response(
    new ReadableStream({
      start(c) {
        for (const p of parts) c.enqueue(enc.encode(p));
        c.close();
      },
    }),
    { status: 200, headers: { "content-type": "text/event-stream" } },
  );

afterEach(() => vi.unstubAllGlobals());

const run = (opts: Partial<Parameters<typeof streamMessage>[0]> = {}) => {
  const events: StreamEvent[] = [];
  const p = streamMessage({ conversationId: "c", message: "hi", clientRequestId: "q", signal: new AbortController().signal, onEvent: (e) => events.push(e), ...opts });
  return { events, p };
};

describe("streamMessage", () => {
  it("delivers ordered events, de-duplicates replays and ignores junk", async () => {
    setCsrf("tok");
    const started = frame("run.started", 1, { run_id: "r1", conversation_id: "c", user_message_id: "u", assistant_message_id: "a" });
    const delta = frame("answer.delta", 2, { message_id: "a", text: "Hello " });
    vi.stubGlobal("fetch", vi.fn(async () => sse(started, ": heartbeat\n\n", delta, delta, "data: not json\n\n", frame("bogus", 9, {}), frame("run.cancelled", 3, { run_id: "r1", message_id: "a" }))));
    const { events, p } = run();
    const out = await p;
    expect(events.map((e) => e.event)).toEqual(["run.started", "answer.delta", "run.cancelled"]);
    expect(out).toEqual({ kind: "stream", terminal: true });
    const init = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0]![1] as RequestInit;
    expect((init.headers as Record<string, string>)["X-CSRF-Token"]).toBe("tok");
    expect(JSON.parse(init.body as string)).toEqual({ message: "hi", client_request_id: "q" });
  });

  it("reports a stream that ended without a terminal event (caller must reconcile, never re-run)", async () => {
    setCsrf("tok");
    vi.stubGlobal("fetch", vi.fn(async () => sse(frame("run.started", 1, { run_id: "r1", conversation_id: "c", user_message_id: "u", assistant_message_id: "a" }))));
    expect(await run().p).toEqual({ kind: "stream", terminal: false });
  });

  it("returns a reference when the request id was already used", async () => {
    setCsrf("tok");
    vi.stubGlobal("fetch", vi.fn(async () => Response.json({ run_id: "r9", status: "completed", user_message_id: "u", assistant_message_id: "a", retrieve: "x" })));
    expect(await run().p).toEqual({ kind: "reference", runId: "r9", status: "completed" });
  });

  it("maps API errors (409, 429) and never retries", async () => {
    setCsrf("tok");
    const f = vi.fn(async () => Response.json({ error: { code: "conversation_busy", message: "Busy.", request_id: "x" } }, { status: 409 }));
    vi.stubGlobal("fetch", f);
    await expect(run().p).rejects.toMatchObject({ status: 409, code: "conversation_busy" });
    expect(f).toHaveBeenCalledTimes(1);
    vi.stubGlobal("fetch", vi.fn(async () => Response.json({ error: { code: "rate_limited", message: "Slow down." } }, { status: 429, headers: { "retry-after": "7" } })));
    await expect(run().p).rejects.toMatchObject({ status: 429, retryAfter: 7 });
  });

  it("raises a friendly error when the network fails", async () => {
    setCsrf("tok");
    vi.stubGlobal("fetch", vi.fn(async () => {
      throw new TypeError("fetch failed");
    }));
    await expect(run().p).rejects.toBeInstanceOf(ApiError);
  });
});
