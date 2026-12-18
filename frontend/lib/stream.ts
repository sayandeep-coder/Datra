/** POST-SSE consumer for /conversations/{id}/messages/stream. Never retries (a retry could start a second paid run). */
import { ApiError, mutationHeaders, notifyUnauthenticated, toApiError } from "@/lib/api";
import { readFrames } from "@/lib/sse";
import { RunReferenceSchema, StreamEventSchema, type StreamEvent } from "@/types/api";

export type StreamOutcome =
  | { kind: "stream"; terminal: boolean } // terminal = a run.completed/error/cancelled event was received
  | { kind: "reference"; runId: string; status: string }; // client_request_id already used: nothing streamed

export async function streamMessage(opts: {
  conversationId: string;
  message: string;
  clientRequestId: string;
  signal: AbortSignal;
  onEvent: (e: StreamEvent) => void;
}): Promise<StreamOutcome> {
  let res: Response;
  try {
    res = await fetch(`/api/v1/conversations/${opts.conversationId}/messages/stream`, {
      method: "POST",
      headers: { ...(await mutationHeaders()), Accept: "text/event-stream, application/json" },
      body: JSON.stringify({ message: opts.message, client_request_id: opts.clientRequestId }),
      credentials: "same-origin",
      cache: "no-store",
      signal: opts.signal,
    });
  } catch (e) {
    if (opts.signal.aborted) throw e;
    throw new ApiError(0, "network", "Cannot reach the server. Check that the backend is running.");
  }
  if (!res.ok) {
    const err = await toApiError(res);
    if (res.status === 401) notifyUnauthenticated();
    throw err;
  }
  const type = res.headers.get("content-type") ?? "";
  if (type.includes("application/json")) {
    const ref = RunReferenceSchema.safeParse(await res.json());
    if (!ref.success) throw new ApiError(502, "bad_contract", "The server returned an unexpected response.");
    return { kind: "reference", runId: ref.data.run_id, status: ref.data.status };
  }
  if (!res.body) throw new ApiError(502, "no_stream", "The server did not return a stream.");

  let terminal = false;
  let lastSeq = 0;
  for await (const frame of readFrames(res.body)) {
    let payload: unknown;
    try {
      payload = JSON.parse(frame.data);
    } catch {
      continue; // malformed frame: ignore, keep the stream alive
    }
    const ev = StreamEventSchema.safeParse(payload);
    if (!ev.success) continue; // unknown/invalid event: ignore
    if (ev.data.seq <= lastSeq) continue; // duplicate or out-of-order replay
    lastSeq = ev.data.seq;
    if (ev.data.event === "run.completed" || ev.data.event === "run.error" || ev.data.event === "run.cancelled") terminal = true;
    opts.onEvent(ev.data);
  }
  return { kind: "stream", terminal };
}
