import "server-only";
import { cookies } from "next/headers";
import { SessionSchema } from "@/types/api";

const BACKEND = (process.env.BACKEND_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");

export type ServerSession =
  | { state: "authenticated"; csrf: string | null; expiresIn: number | null }
  | { state: "anonymous" }
  | { state: "down" };

/**
 * Asks the backend whether the browser's session cookie is a LIVE session (not merely present).
 * Runs on the server before any page HTML is produced, so a stale cookie never shows the workspace.
 */
export async function getServerSession(): Promise<ServerSession> {
  const token = (await cookies()).get("datra_session")?.value;
  if (!token) return { state: "anonymous" };
  try {
    const res = await fetch(`${BACKEND}/api/v1/auth/session`, {
      headers: { cookie: `datra_session=${token}` },
      cache: "no-store",
      signal: AbortSignal.timeout(4000),
    });
    if (!res.ok) return { state: "down" };
    const s = SessionSchema.parse(await res.json());
    return s.authenticated ? { state: "authenticated", csrf: s.csrf_token ?? null, expiresIn: s.expires_in ?? null } : { state: "anonymous" };
  } catch {
    return { state: "down" };
  }
}
