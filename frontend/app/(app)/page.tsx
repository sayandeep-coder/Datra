"use client";

import { useState } from "react";
import { ArrowUpRight } from "lucide-react";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Composer } from "@/components/chat/Composer";
import { Thinking } from "@/components/chat/AssistantMessage";
import { createConversation, health } from "@/lib/api";
import { setPending } from "@/lib/pending";

const SUGGESTIONS = ["How is our business performing?", "Analyse delivery performance.", "Show customer satisfaction trends.", "Compare monthly revenue."];

export default function WelcomePage() {
  const router = useRouter();
  const qc = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [sent, setSent] = useState<string | null>(null);
  const [seed, setSeed] = useState({ key: 0, text: "" });
  const status = useQuery({ queryKey: ["health"], queryFn: health, refetchInterval: 60_000 });

  /** The conversation is created on the first valid question; the question itself is streamed from the chat route. */
  const start = async (text: string): Promise<boolean> => {
    setError(null);
    setStarting(true);
    setSent(text); // the question appears instantly; the chat is created while it is on screen
    try {
      const c = await createConversation();
      setPending({ conversationId: c.id, text, requestId: crypto.randomUUID() });
      void qc.invalidateQueries({ queryKey: ["conversations"] }); // refresh in the background; never block navigation
      router.push(`/chat/${c.id}`);
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not start a chat.");
      setStarting(false);
      setSent(null);
      return false;
    }
  };

  if (sent) {
    return (
      <div className="flex-1 overflow-y-auto px-page-margin py-section">
        <div className="mx-auto flex max-w-3xl flex-col gap-section pt-8">
          <div className="flex justify-end">
            <div className="max-w-xl rounded-xl bg-surface-container-high px-gutter-lg py-gutter-md">
              <p className="whitespace-pre-wrap break-words text-body-lg text-on-surface">{sent}</p>
            </div>
          </div>
          <Thinking />
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-1 flex-col items-center justify-center px-page-margin pb-section pt-16">
      <div className="flex w-full max-w-2xl flex-col items-center gap-gutter-xl">
        <h1 className="text-balance text-center font-display text-display-lg-mobile text-on-surface md:text-display-lg">What would you like to know about your data?</h1>
        <Composer
          key={seed.key}
          variant="hero"
          busy={starting}
          initialDraft={seed.text}
          placeholder="Ask anything about orders, delivery times, or customer feedback..."
          onSend={start}
          footer={
            <span className="flex items-center gap-gutter-sm" role="status">
              <span className={`h-2 w-2 rounded-full ${status.data?.ok ? "bg-success" : "bg-warning"}`} aria-hidden />
              {status.data?.ok ? "Backend connected" : status.isLoading ? "Checking connection…" : "Backend degraded or unreachable"}
            </span>
          }
        />
        {error && (
          <p role="alert" className="text-label-lg text-error">
            {error}
          </p>
        )}
        <div className="grid w-full grid-cols-1 gap-gutter-md sm:grid-cols-2" aria-label="Example questions">
          {SUGGESTIONS.map((q) => (
            <button
              key={q}
              type="button"
              onClick={() => setSeed((c) => ({ key: c.key + 1, text: q }))}
              className="group flex items-center justify-between gap-gutter-md rounded-xl bg-surface-container px-gutter-lg py-gutter-md text-left text-body-md text-on-surface-variant transition-colors duration-state-change hover:bg-surface-container-high hover:text-on-surface focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
            >
              <span>{q}</span>
              <ArrowUpRight size={16} className="shrink-0 text-on-surface-variant opacity-0 transition-opacity duration-state-change group-hover:opacity-100 group-focus-visible:opacity-100" aria-hidden />
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
