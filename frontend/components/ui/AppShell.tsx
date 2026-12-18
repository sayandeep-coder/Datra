"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Menu, PanelLeftOpen } from "lucide-react";
import { Sidebar } from "@/components/sidebar/Sidebar";
import { LogoMark } from "@/components/ui/Logo";
import { UNAUTH_EVENT, getSession, setCsrf } from "@/lib/api";

/** Responsive shell: collapsible sidebar on desktop, accessible drawer on small screens. Also guards the session. */
export function AppShell({ children, session: initial }: { children: React.ReactNode; session: { csrf: string | null; expiresIn: number | null } | null }) {
  const router = useRouter();
  const pathname = usePathname();
  const qc = useQueryClient();
  const [collapsed, setCollapsed] = useState(false);
  const [drawerAt, setDrawerAt] = useState<string | null>(null);
  const drawer = drawerAt === pathname; // tied to the route, so navigating always closes it
  const setDrawer = useCallback((open: boolean) => setDrawerAt(open ? pathname : null), [pathname]);
  const drawerRef = useRef<HTMLDivElement>(null);
  const opener = useRef<HTMLButtonElement>(null);

  // the server already proved the session is live: seed the CSRF token and the cache so nothing is fetched or flashed again
  useState(() => {
    if (initial?.csrf) setCsrf(initial.csrf);
  });
  const session = useQuery({
    queryKey: ["session"],
    queryFn: getSession,
    staleTime: 60_000,
    retry: false,
    enabled: initial !== null,
    initialData: initial ? { authenticated: true, csrf_token: initial.csrf, expires_in: initial.expiresIn } : undefined,
  });
  const toLogin = useCallback(() => {
    qc.clear();
    router.replace("/login");
  }, [qc, router]);

  useEffect(() => {
    window.addEventListener(UNAUTH_EVENT, toLogin);
    return () => window.removeEventListener(UNAUTH_EVENT, toLogin);
  }, [toLogin]);
  useEffect(() => {
    if (session.data && !session.data.authenticated) toLogin();
  }, [session.data, toLogin]);

  useEffect(() => {
    if (!drawer) return;
    const el = drawerRef.current;
    const prev = (opener.current ?? document.activeElement) as HTMLElement | null;
    el?.querySelector<HTMLElement>("button, a, input")?.focus();
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") setDrawer(false);
      if (e.key === "Tab" && el) {
        const f = [...el.querySelectorAll<HTMLElement>("button, a[href], input")].filter((n) => !n.hasAttribute("disabled"));
        const first = f[0];
        const last = f[f.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last?.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first?.focus();
        }
      }
    };
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("keydown", key);
      prev?.focus();
    };
  }, [drawer, setDrawer]);

  if (session.data && !session.data.authenticated) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-surface" role="status">
        <LogoMark size={28} className="animate-pulse text-primary motion-reduce:animate-none" />
        <span className="sr-only">Loading…</span>
      </div>
    );
  }
  if (initial === null || session.error) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-gutter-md bg-surface p-page-margin text-center" role="alert">
        <p className="text-body-lg text-on-surface">Cannot reach the Datra server.</p>
        <p className="text-label-sm text-on-surface-variant">Start the backend, then try again.</p>
        <button type="button" onClick={() => router.refresh()} className="btn-secondary">
          Try again
        </button>
      </div>
    );
  }

  return (
    <div className="flex h-screen overflow-hidden bg-surface">
      <aside aria-label="Sidebar" className={`${collapsed ? "md:hidden" : "md:flex"} hidden w-[260px] shrink-0`}>
        <Sidebar onCollapse={() => setCollapsed(true)} />
      </aside>

      {drawer && (
        <div className="fixed inset-0 z-40 md:hidden">
          <div className="absolute inset-0 bg-black/60" onClick={() => setDrawer(false)} aria-hidden />
          <div ref={drawerRef} role="dialog" aria-modal="true" aria-label="Conversations" className="absolute inset-y-0 left-0 w-[min(85vw,300px)]">
            <Sidebar onNavigate={() => setDrawer(false)} />
          </div>
        </div>
      )}

      <div className="relative flex min-w-0 flex-1 flex-col">
        <div className="absolute left-gutter-md top-gutter-md z-10 flex gap-gutter-xs">
          <button ref={opener} type="button" onClick={() => setDrawer(true)} aria-label="Open conversations" className="icon-btn md:hidden">
            <Menu size={18} aria-hidden />
          </button>
          {collapsed && (
            <button type="button" onClick={() => setCollapsed(false)} aria-label="Expand sidebar" className="icon-btn hidden md:inline-flex">
              <PanelLeftOpen size={18} aria-hidden />
            </button>
          )}
        </div>
        <main id="main" className="flex min-h-0 flex-1 flex-col">
          {children}
        </main>
      </div>
    </div>
  );
}
