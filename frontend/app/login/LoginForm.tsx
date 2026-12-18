"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Eye, EyeOff, Loader2 } from "lucide-react";
import { LogoMark } from "@/components/ui/Logo";
import { ApiError, login } from "@/lib/api";

export function LoginForm({ backendDown = false }: { backendDown?: boolean }) {
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(backendDown ? "Cannot reach the Datra server. Make sure the backend is running." : null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await login(username.trim(), password);
      router.replace("/");
    } catch (err) {
      setPassword("");
      if (err instanceof ApiError) {
        setError(
          err.status === 401
            ? "Incorrect username or password."
            : err.status === 429
              ? `Too many attempts. Try again${err.retryAfter ? ` in ${Math.ceil(err.retryAfter / 60)} min` : " later"}.`
              : err.code === "auth_not_configured"
                ? "Sign-in is not configured on the server."
                : err.status === 0 || err.status === 502
                  ? "Cannot reach the Datra server. Make sure the backend is running."
                  : err.message,
        );
      } else setError("Something went wrong. Please try again.");
      setBusy(false);
    }
  };

  return (
    <main id="main" className="flex min-h-screen items-center justify-center bg-surface px-page-margin py-section">
      <div className="flex w-full max-w-sm flex-col gap-gutter-xl">
        <div className="flex flex-col items-center gap-gutter-md text-center">
          <LogoMark size={36} />
          <h1 className="font-display text-headline-lg text-on-surface">Sign in to Datra</h1>
          <p className="text-body-md text-on-surface-variant">Talk to your data.</p>
        </div>

        <form onSubmit={submit} className="flex flex-col gap-gutter-lg rounded-md border border-outline-variant bg-surface-container p-gutter-xl" noValidate>
          {error && (
            <p role="alert" className="rounded border border-error-container bg-error-container/30 px-gutter-md py-gutter-sm text-label-lg text-on-error-container">
              {error}
            </p>
          )}
          <label className="flex flex-col gap-gutter-xs">
            <span className="text-label-lg text-on-surface">Username</span>
            <input
              type="text"
              name="username"
              autoComplete="username"
              autoFocus
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              aria-invalid={!!error || undefined}
              className="w-full rounded border border-outline-variant bg-surface px-gutter-md py-gutter-sm text-body-md text-on-surface focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary"
            />
          </label>
          <label className="flex flex-col gap-gutter-xs">
            <span className="text-label-lg text-on-surface">Password</span>
            <span className="relative flex items-center">
              <input
                type={show ? "text" : "password"}
                name="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                aria-invalid={!!error || undefined}
                className="w-full rounded border border-outline-variant bg-surface py-gutter-sm pl-gutter-md pr-10 text-body-md text-on-surface focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary"
              />
              <button type="button" onClick={() => setShow((s) => !s)} aria-label={show ? "Hide password" : "Show password"} aria-pressed={show} className="icon-btn absolute right-1">
                {show ? <EyeOff size={16} aria-hidden /> : <Eye size={16} aria-hidden />}
              </button>
            </span>
          </label>
          <button type="submit" disabled={busy || !username.trim() || !password} className="btn-primary w-full">
            {busy ? <Loader2 size={16} className="animate-spin motion-reduce:animate-none" aria-hidden /> : null}
            {busy ? "Signing in…" : "Sign in"}
          </button>
        </form>
      </div>
    </main>
  );
}
