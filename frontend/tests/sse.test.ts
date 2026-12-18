import { describe, expect, it } from "vitest";
import { SseParser, readFrames } from "@/lib/sse";
import { StreamEventSchema } from "@/types/api";

const frame = (event: string, seq: number, data: object) => `event: ${event}\nid: ${seq}\ndata: ${JSON.stringify({ seq, event, run_id: "r", data })}\n\n`;

describe("SseParser", () => {
  it("parses a whole frame", () => {
    const f = new SseParser().feed("event: progress\nid: 2\ndata: {\"a\":1}\n\n");
    expect(f).toEqual([{ event: "progress", id: "2", data: '{"a":1}' }]);
  });

  it("handles every possible split of the input", () => {
    const text = frame("answer.delta", 1, { text: "héllo " }) + ": heartbeat\n\n" + frame("run.completed", 2, { x: 1 });
    for (let i = 1; i < text.length; i++) {
      const p = new SseParser();
      const got = [...p.feed(text.slice(0, i)), ...p.feed(text.slice(i))];
      expect(got.map((f) => f.event)).toEqual(["answer.delta", "run.completed"]);
    }
  });

  it("joins multi-line data, ignores comments, supports CRLF and CR", () => {
    const f = new SseParser().feed(": ping\r\nevent: x\r\ndata: a\r\ndata: b\r\n\r\n");
    expect(f).toEqual([{ event: "x", id: null, data: "a\nb" }]);
    expect(new SseParser().feed("data: z\r\rdata: y\r\r\n")[1]?.data).toBe("y");
  });

  it("waits when a CR may be half of CRLF", () => {
    const p = new SseParser();
    expect(p.feed("data: a\r")).toEqual([]);
    expect(p.feed("\n\r\n")).toEqual([{ event: "message", id: null, data: "a" }]);
  });

  it("drops an unterminated trailing frame", () => {
    const p = new SseParser();
    expect(p.feed("data: partial")).toEqual([]);
    p.end();
    expect(p.feed("\n\n")).toEqual([]);
  });
});

describe("readFrames (bytes)", () => {
  it("decodes multi-byte UTF-8 split across chunks", async () => {
    const bytes = new TextEncoder().encode(frame("answer.delta", 1, { text: "₹ 5 – 日本" }));
    const mid = bytes.indexOf(0xe2) + 1; // inside the 3-byte "₹"
    const body = new ReadableStream<Uint8Array>({
      start(c) {
        c.enqueue(bytes.slice(0, mid));
        c.enqueue(bytes.slice(mid));
        c.close();
      },
    });
    const out = [];
    for await (const f of readFrames(body)) out.push(f);
    expect(JSON.parse(out[0]!.data).data.text).toBe("₹ 5 – 日本");
  });
});

describe("StreamEventSchema", () => {
  it("accepts the Phase 3 contract and rejects unknown events", () => {
    const ok = StreamEventSchema.safeParse({ seq: 1, event: "progress", run_id: "r", data: { stage: "planning", label: "x", state: "started" } });
    expect(ok.success).toBe(true);
    expect(StreamEventSchema.safeParse({ seq: 1, event: "nope", data: {} }).success).toBe(false);
  });
});
