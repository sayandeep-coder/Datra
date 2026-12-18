"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, cancelRun, getMessages, getRun, parseArtifacts } from "@/lib/api";
import { streamMessage } from "@/lib/stream";
import { clearPending, peekPending } from "@/lib/pending";

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
import type { Artifact, Envelope, Message, StreamEvent } from "@/types/api";

export interface ProgressStep {
  stage: string;
  label: string;
  state: "started" | "done";
}

export type LivePhase = "sending" | "streaming" | "stopping" | "finishing" | "error" | "cancelled";

/** The in-flight (not yet reconciled with the database) turn of THIS conversation. */
export interface Live {
  requestId: string;
  userText: string;
  runId?: string;
  assistantId?: string;
  progress: ProgressStep[];
  text: string;
  artifacts: Artifact[];
  response?: Envelope;
  phase: LivePhase;
  error?: string;
  retryable?: boolean;
}

const TERMINAL_RUN = new Set(["completed", "failed", "cancelled", "interrupted"]);

export function useChat(conversationId: string) {
  const qc = useQueryClient();
  const messagesQ = useQuery({ queryKey: ["messages", conversationId], queryFn: () => getMessages(conversationId), staleTime: 0 });
  // a question handed over from the welcome screen is on screen from the very first paint (no waiting for the network)
  const [live, setLive] = useState<Live | null>(() => {
    const p = peekPending(conversationId);
    return p ? { requestId: p.requestId, userText: p.text, progress: [], text: "", artifacts: [], phase: "sending" } : null;
  });
  const [typed, setTyped] = useState(0);
  const typedRef = useRef(0);
  const [blocksReady, setBlocksReady] = useState(false); // charts/tables swap from skeleton to real content
  const blocksRef = useRef(false);
  const [notice, setNotice] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const liveRef = useRef<Live | null>(null);
  const busyRef = useRef(false);
  const mounted = useRef(true);

  const patch = useCallback((fn: (l: Live) => Live) => {
    setLive((cur) => {
      if (!cur) return cur;
      const next = fn(cur);
      liveRef.current = next;
      return next;
    });
  }, []);

  const reconcile = useCallback(async () => {
    await Promise.all([
      qc.invalidateQueries({ queryKey: ["conversations"] }),
      qc.invalidateQueries({ queryKey: ["conversation", conversationId] }),
      qc.fetchQuery({ queryKey: ["messages", conversationId], queryFn: () => getMessages(conversationId), staleTime: 0 }),
    ]);
  }, [qc, conversationId]);

  const finish = useCallback(async () => {
    // let the typing animation reach the end of the answer before swapping in the stored copy
    const deadline = Date.now() + 12000;
    while (
      mounted.current &&
      liveRef.current &&
      (typedRef.current < liveRef.current.text.length || (liveRef.current.artifacts.length > 0 && !blocksRef.current)) &&
      Date.now() < deadline
    )
      await sleep(40);
    try {
      await reconcile();
    } catch {
      /* keep the live view if the reload fails; the user can refresh */
    }
    if (!mounted.current) return;
    setLive(null);
    liveRef.current = null;
    busyRef.current = false;
  }, [reconcile]);

  const onEvent = useCallback(
    (e: StreamEvent) => {
      switch (e.event) {
        case "run.started":
          patch((l) => ({ ...l, runId: e.data.run_id, assistantId: e.data.assistant_message_id, phase: l.phase === "stopping" ? "stopping" : "streaming" }));
          break;
        case "progress":
          patch((l) => {
            const i = l.progress.findIndex((p) => p.stage === e.data.stage);
            const step: ProgressStep = { stage: e.data.stage, label: e.data.label, state: e.data.state };
            const progress = i === -1 ? [...l.progress, step] : l.progress.map((p, j) => (j === i ? step : p));
            return { ...l, progress };
          });
          break;
        case "answer.delta":
          patch((l) => (l.assistantId && e.data.message_id !== l.assistantId ? l : { ...l, text: l.text + e.data.text }));
          break;
        case "artifact": {
          const [art] = parseArtifacts([{ id: e.data.id, kind: e.data.kind, spec: e.data.spec }]);
          if (art) patch((l) => (l.artifacts.some((a) => a.id === art.id) ? l : { ...l, artifacts: [...l.artifacts, art] }));
          break;
        }
        case "run.completed":
          patch((l) => ({ ...l, response: e.data.response, text: e.data.response.answer, phase: "finishing" }));
          break;
        case "run.error":
          patch((l) => ({ ...l, phase: "error", error: e.data.message, retryable: e.data.retryable }));
          break;
        case "run.cancelled":
          patch((l) => ({ ...l, phase: "cancelled" }));
          break;
      }
    },
    [patch],
  );

  /** After a transport loss: ask the server what happened to the run instead of guessing. */
  const reconcileRun = useCallback(
    async (runId: string) => {
      for (let i = 0; i < 90 && mounted.current; i++) {
        try {
          const run = await getRun(runId);
          if (TERMINAL_RUN.has(run.status)) break;
        } catch (e) {
          if (e instanceof ApiError && e.status === 404) break;
        }
        await new Promise((r) => setTimeout(r, 2000));
      }
      await finish();
    },
    [finish],
  );

  const send = useCallback(
    async (text: string, requestId?: string): Promise<boolean> => {
      const message = text.trim();
      if (!message || busyRef.current) return false;
      busyRef.current = true;
      setNotice(null);
      const reqId = requestId ?? crypto.randomUUID();
      typedRef.current = 0;
      setTyped(0);
      blocksRef.current = false;
      setBlocksReady(false);
      const first: Live = { requestId: reqId, userText: message, progress: [], text: "", artifacts: [], phase: "sending" };
      liveRef.current = first;
      setLive(first);
      const ac = new AbortController();
      abortRef.current = ac;
      try {
        const out = await streamMessage({ conversationId, message, clientRequestId: reqId, signal: ac.signal, onEvent });
        if (out.kind === "reference") {
          setNotice("That question was already submitted; showing the saved result.");
          await reconcileRun(out.runId);
          return true;
        }
        const cur = liveRef.current;
        if (!out.terminal && cur?.runId && !ac.signal.aborted) {
          // stream dropped before a terminal event: never re-run, just reconcile the stored state
          patch((l) => ({ ...l, phase: "finishing" }));
          await reconcileRun(cur.runId);
          return true;
        }
        if (cur && (cur.phase === "error" || cur.phase === "cancelled")) {
          // let the stored (failed/cancelled) message replace the live view, but keep the notice
          await finish();
          if (cur.phase === "error" && mounted.current) setNotice(cur.error ?? "The answer could not be completed.");
          return true;
        }
        await finish();
        return true;
      } catch (e) {
        if (ac.signal.aborted) {
          const cur = liveRef.current;
          if (cur?.runId) await reconcileRun(cur.runId);
          else await finish();
          return false;
        }
        const msg =
          e instanceof ApiError
            ? e.status === 429
              ? `Too many questions at once. Try again${e.retryAfter ? ` in ${e.retryAfter}s` : " shortly"}.`
              : e.message
            : "Something went wrong.";
        if (mounted.current) {
          setLive(null);
          liveRef.current = null;
          setNotice(msg);
        }
        busyRef.current = false;
        return false;
      } finally {
        abortRef.current = null;
      }
    },
    [conversationId, onEvent, finish, reconcileRun, patch],
  );

  const stop = useCallback(async () => {
    const cur = liveRef.current;
    if (!cur) return;
    patch((l) => ({ ...l, phase: "stopping" }));
    if (!cur.runId) {
      abortRef.current?.abort(); // run not created yet: dropping the request stops it
      return;
    }
    try {
      await cancelRun(cur.runId);
    } catch {
      /* the stream (or reconcile) reports the real terminal state */
    }
  }, [patch]);

  // Recover a run that was left in progress (page refresh / dropped connection): poll its status, never replay tokens.
  const messages: Message[] = messagesQ.data ?? [];
  const last = messages[messages.length - 1];
  const orphanRunId = !live && last?.role === "assistant" && last.status === "pending" ? (last.run_id ?? null) : null;
  useEffect(() => {
    if (!orphanRunId) return;
    let stopped = false;
    const tick = async () => {
      try {
        const run = await getRun(orphanRunId);
        if (TERMINAL_RUN.has(run.status) && !stopped) await reconcile();
      } catch {
        /* retry on next tick */
      }
    };
    const t = setInterval(tick, 2500);
    void tick();
    return () => {
      stopped = true;
      clearInterval(t);
    };
  }, [orphanRunId, reconcile]);

  // typewriter: reveal the (already verified) answer smoothly, faster when far behind
  const hasLive = live !== null;
  useEffect(() => {
    if (!hasLive) return;
    let raf = 0;
    const tick = () => {
      const target = liveRef.current?.text.length ?? 0;
      if (typedRef.current < target) {
        typedRef.current = Math.min(target, typedRef.current + Math.max(2, Math.ceil((target - typedRef.current) / 40)));
        setTyped(typedRef.current);
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [hasLive]);

  // after the text is fully typed, show skeleton boxes for the charts/tables for a moment, then the real content
  const textDone = live !== null && typed >= live.text.length;
  const hasBlocks = (live?.artifacts.length ?? 0) > 0;
  useEffect(() => {
    if (!textDone || !hasBlocks || blocksReady) return;
    const t = setTimeout(() => {
      blocksRef.current = true;
      setBlocksReady(true);
    }, 700);
    return () => clearTimeout(t);
  }, [textDone, hasBlocks, blocksReady]);

  // First question handed over from the welcome screen (timer so React strict-mode re-mounts never double-start).
  useEffect(() => {
    const p = peekPending(conversationId);
    if (!p) return;
    const t = setTimeout(() => {
      clearPending(conversationId);
      void send(p.text, p.requestId);
    }, 0);
    return () => clearTimeout(t);
  }, [conversationId, send]);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      abortRef.current?.abort(); // leaving the chat disconnects the stream; the server then cancels the run
    };
  }, []);

  return {
    messages,
    loading: messagesQ.isLoading,
    loadError: messagesQ.error as Error | null,
    live,
    typed,
    blocksReady,
    notice,
    dismissNotice: () => setNotice(null),
    busy: live !== null || orphanRunId !== null,
    recovering: orphanRunId !== null,
    send,
    stop,
    refetch: messagesQ.refetch,
  };
}
