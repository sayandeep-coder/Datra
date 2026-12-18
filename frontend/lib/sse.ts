/** Incremental Server-Sent Events parser (WHATWG rules): any chunking, \n \r\n \r line ends, comments, multi-line data. */

export interface SseFrame {
  event: string;
  id: string | null;
  data: string;
}

export class SseParser {
  private buf = "";
  private event = "";
  private id: string | null = null;
  private data: string[] = [];

  /** Feed decoded text; returns every frame completed by it. */
  feed(chunk: string): SseFrame[] {
    this.buf += chunk;
    const out: SseFrame[] = [];
    for (;;) {
      const m = /\r\n|\n|\r/.exec(this.buf);
      if (!m) break;
      // A trailing "\r" might be the first half of "\r\n": wait for more input.
      if (m[0] === "\r" && m.index + 1 === this.buf.length) break;
      const line = this.buf.slice(0, m.index);
      this.buf = this.buf.slice(m.index + m[0].length);
      const frame = this.line(line);
      if (frame) out.push(frame);
    }
    return out;
  }

  /** Call when the stream ends: a final unterminated frame is discarded per spec. */
  end(): void {
    this.buf = "";
    this.event = "";
    this.data = [];
  }

  private line(line: string): SseFrame | null {
    if (line === "") {
      if (this.data.length === 0) {
        this.event = "";
        return null;
      }
      const frame = { event: this.event || "message", id: this.id, data: this.data.join("\n") };
      this.event = "";
      this.data = [];
      return frame;
    }
    if (line.startsWith(":")) return null; // comment / heartbeat
    const i = line.indexOf(":");
    const field = i === -1 ? line : line.slice(0, i);
    let value = i === -1 ? "" : line.slice(i + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "event") this.event = value;
    else if (field === "data") this.data.push(value);
    else if (field === "id") this.id = value;
    return null;
  }
}

/** Decode a byte stream (UTF-8, multi-byte characters may be split across chunks) into frames. */
export async function* readFrames(body: ReadableStream<Uint8Array>): AsyncGenerator<SseFrame> {
  const reader = body.getReader();
  const decoder = new TextDecoder("utf-8");
  const parser = new SseParser();
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      for (const f of parser.feed(decoder.decode(value, { stream: true }))) yield f;
    }
    const tail = decoder.decode();
    if (tail) for (const f of parser.feed(tail)) yield f;
    parser.end();
  } finally {
    reader.releaseLock();
  }
}
