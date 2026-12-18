import { NextResponse, type NextRequest } from "next/server";

/** Cheap gate: pages need the backend's session cookie, otherwise go to /login. The backend still authorises every API call. */
export function proxy(req: NextRequest) {
  const { pathname } = req.nextUrl;
  const hasCookie = req.cookies.has("datra_session");
  if (pathname === "/login") return NextResponse.next(); // the page itself checks the real session (a stale cookie must not loop)
  if (!hasCookie) return NextResponse.redirect(new URL("/login", req.url));
  return NextResponse.next();
}

export const config = { matcher: ["/((?!api|_next|favicon.ico|logo.svg|.*\\..*).*)"] };
