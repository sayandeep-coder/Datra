/** The single typed API client. All calls go to this app's own origin (/api/*), which the Next.js server forwards to the backend. */
import { z } from "zod";
import {
  ArtifactSchema,
  ConversationListSchema,
  ConversationSchema,
  ErrorBodySchema,
  MessageListSchema,
  RunSchema,
  SessionSchema,
  type Artifact,
  type Conversation,
  type Message,
  type Run,
} from "@/types/api";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public requestId?: string,
    public retryAfter?: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export const UNAUTH_EVENT = "datra:unauthenticated";
let csrfToken: string | null = null;
export const setCsrf = (t: string | null) => {
  csrfToken = t;
};

export async function toApiError(res: Response): Promise<ApiError> {
  let code = "http_error";
  let message = `Request failed (${res.status}).`;
  let rid: string | undefined;
  try {
    const parsed = ErrorBodySchema.safeParse(await res.json());
    if (parsed.success) ({ code, message, request_id: rid } = parsed.data.error);
  } catch {
    /* non-JSON error body */
  }
  const ra = Number(res.headers.get("retry-after"));
  return new ApiError(res.status, code, message, rid, Number.isFinite(ra) && ra > 0 ? ra : undefined);
}

async function ensureCsrf(): Promise<string | null> {
  if (csrfToken) return csrfToken;
  const s = await getSession();
  return s.csrf_token ?? null;
}

export async function mutationHeaders(json = true): Promise<Record<string, string>> {
  const h: Record<string, string> = {};
  if (json) h["Content-Type"] = "application/json";
  const t = await ensureCsrf();
  if (t) h["X-CSRF-Token"] = t;
  return h;
}

export function notifyUnauthenticated(): void {
  csrfToken = null;
  if (typeof window !== "undefined") window.dispatchEvent(new Event(UNAUTH_EVENT));
}

async function call<T>(method: string, path: string, schema: z.ZodType<T> | null, body?: unknown, opts: { auth?: boolean } = {}): Promise<T> {
  const mutating = method !== "GET";
  const headers = mutating ? await mutationHeaders(body !== undefined) : {};
  let res: Response;
  try {
    res = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body), credentials: "same-origin", cache: "no-store" });
  } catch {
    throw new ApiError(0, "network", "Cannot reach the server. Check that the backend is running.");
  }
  if (!res.ok) {
    const err = await toApiError(res);
    if (res.status === 401 && opts.auth !== false) notifyUnauthenticated();
    throw err;
  }
  if (res.status === 204 || schema === null) return undefined as T;
  const parsed = schema.safeParse(await res.json());
  if (!parsed.success) throw new ApiError(502, "bad_contract", "The server returned an unexpected response.");
  return parsed.data;
}

// ---- auth -------------------------------------------------------------------------------------------------------
export async function getSession() {
  const s = await call("GET", "/api/v1/auth/session", SessionSchema, undefined, { auth: false });
  setCsrf(s.csrf_token ?? null);
  return s;
}
export async function login(username: string, password: string) {
  const s = await call("POST", "/api/v1/auth/login", SessionSchema, { username, password }, { auth: false });
  setCsrf(s.csrf_token ?? null);
  return s;
}
export async function logout(): Promise<void> {
  try {
    await call("POST", "/api/v1/auth/logout", null, undefined, { auth: false });
  } finally {
    setCsrf(null);
  }
}

// ---- conversations ----------------------------------------------------------------------------------------------
export const listConversations = (p: { cursor?: string | null; q?: string; archived?: boolean; limit?: number }) => {
  const qs = new URLSearchParams({ limit: String(p.limit ?? 30) });
  if (p.cursor) qs.set("cursor", p.cursor);
  if (p.q) qs.set("q", p.q);
  if (p.archived) qs.set("archived", "true");
  return call("GET", `/api/v1/conversations?${qs}`, ConversationListSchema);
};
export const createConversation = (title?: string) => call("POST", "/api/v1/conversations", ConversationSchema, title ? { title } : {});
export const getConversation = (id: string) => call("GET", `/api/v1/conversations/${id}`, ConversationSchema);
export const patchConversation = (id: string, patch: { title?: string; archived?: boolean }): Promise<Conversation> =>
  call("PATCH", `/api/v1/conversations/${id}`, ConversationSchema, patch);
export const deleteConversation = (id: string) => call("DELETE", `/api/v1/conversations/${id}?confirm=true`, null);

/** Artifacts are validated one by one: a malformed block is dropped, the rest of the message still renders. */
export function parseArtifacts(raw: unknown[]): Artifact[] {
  const out: Artifact[] = [];
  for (const a of raw) {
    const p = ArtifactSchema.safeParse(a);
    if (p.success) out.push(p.data);
  }
  return out;
}

export async function getMessages(id: string): Promise<Message[]> {
  const all: Message[] = [];
  let after = 0;
  for (let page = 0; page < 50; page++) {
    const r = await call("GET", `/api/v1/conversations/${id}/messages?after=${after}&limit=200`, MessageListSchema);
    all.push(...r.items.map((m) => ({ ...m, artifacts: parseArtifacts(m.artifacts) })));
    if (r.next_cursor == null) break;
    after = r.next_cursor;
  }
  return all;
}

// ---- runs -------------------------------------------------------------------------------------------------------
export const getRun = (id: string): Promise<Run> => call("GET", `/api/v1/runs/${id}`, RunSchema);
export const cancelRun = (id: string): Promise<Run> => call("POST", `/api/v1/runs/${id}/cancel`, RunSchema);

export async function health(): Promise<{ ok: boolean; status: string }> {
  try {
    const r = await fetch("/api/health/ready", { cache: "no-store", credentials: "same-origin" });
    const j = (await r.json()) as { status?: string };
    return { ok: r.ok, status: j.status ?? "unknown" };
  } catch {
    return { ok: false, status: "unreachable" };
  }
}
