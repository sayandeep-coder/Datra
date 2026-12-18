"use client";

import { useEffect, useRef } from "react";
import type { Message } from "@/types/api";
import type { Live } from "@/hooks/useChat";
import { AssistantMessage } from "@/components/chat/AssistantMessage";

function UserBubble({ text }: { text: string }) {
  return (
    <div className="flex justify-end">
      <div className="max-w-xl rounded-xl bg-surface-container-high px-gutter-lg py-gutter-md">
        <p className="whitespace-pre-wrap break-words text-body-lg text-on-surface">{text}</p>
      </div>
    </div>
  );
}

export function Transcript({
  messages,
  live,
  typed,
  blocksReady,
  recovering,
  onFollowUp,
}: {
  messages: Message[];
  live: Live | null;
  typed: number;
  blocksReady: boolean;
  recovering: boolean;
  onFollowUp: (q: string) => void;
}) {
  const scroller = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  const lastId = messages[messages.length - 1]?.id;

  useEffect(() => {
    const el = scroller.current;
    if (el && stick.current) el.scrollTo({ top: el.scrollHeight });
  }, [messages.length, lastId, typed, live?.artifacts.length, live?.progress.length, live?.phase]);

  const busy = live !== null || recovering;
  const lastAssistant = [...messages].reverse().find((m) => m.role === "assistant");
  // once the stored answer for this run is loaded, the stored copy replaces the live one (no duplicate flash)
  const persisted = !!live?.runId && messages.some((m) => m.run_id === live.runId && m.role === "assistant" && m.status !== "pending");
  const terminal = live !== null && (live.phase === "finishing" || live.phase === "error" || live.phase === "cancelled");
  const revealed = live ? typed >= live.text.length : true; // text fully typed
  const blocksDone = revealed && (!live || live.artifacts.length === 0 || blocksReady);
  const streaming = live !== null && (!terminal || !blocksDone);
  const shown = live ? live.text.slice(0, typed) : "";
  // 1) text  2) skeleton boxes (only if there are charts/tables)  3) the real charts/tables
  const skeletons = revealed && live && !blocksReady ? live.artifacts.map((a) => a.kind) : [];
  const lastStep = live?.progress[live.progress.length - 1]?.label;

  return (
    <div
      ref={scroller}
      onScroll={(e) => {
        const el = e.currentTarget;
        stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 120; // follow the stream unless the reader scrolled up
      }}
      className="flex-1 overflow-y-auto px-page-margin py-section"
    >
      <div className="mx-auto flex max-w-3xl flex-col gap-section">
        {messages.map((m) =>
          m.role === "user" ? (
            <UserBubble key={m.id} text={m.text} />
          ) : (
            <AssistantMessage
              key={m.id}
              text={m.status === "pending" ? "" : m.text}
              response={m.response}
              artifacts={m.artifacts}
              status={m.status}
              streaming={m.status === "pending" && recovering}
              followUpsDisabled={busy}
              onFollowUp={m.id === lastAssistant?.id ? onFollowUp : undefined}
            />
          ),
        )}
        {live && !persisted && (
          <>
            <UserBubble text={live.userText} />
            <AssistantMessage
              text={shown}
              response={live.response}
              artifacts={blocksReady ? live.artifacts : []}
              statusLabel={lastStep}
              skeletons={skeletons}
              streaming={streaming}
              stopping={live.phase === "stopping"}
              status={live.phase === "cancelled" ? "cancelled" : live.phase === "error" ? "failed" : "complete"}
              errorText={live.phase === "error" ? live.error : undefined}
            />
          </>
        )}
      </div>
    </div>
  );
}
