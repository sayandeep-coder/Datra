"use client";

import { use } from "react";
import { useQuery } from "@tanstack/react-query";
import { Composer } from "@/components/chat/Composer";
import { Transcript } from "@/components/chat/Transcript";
import { useChat } from "@/hooks/useChat";
import { ApiError, getConversation } from "@/lib/api";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export default function ChatPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  if (!UUID.test(id)) return <NotFound />;
  // keyed by id: switching chats remounts everything, so streaming state can never leak between conversations
  return <Chat key={id} id={id} />;
}

function NotFound({ text = "This conversation could not be found." }: { text?: string }) {
  return (
    <div className="flex flex-1 items-center justify-center p-page-margin text-center" role="alert">
      <p className="text-body-lg text-on-surface-variant">{text}</p>
    </div>
  );
}

function Chat({ id }: { id: string }) {
  const conv = useQuery({ queryKey: ["conversation", id], queryFn: () => getConversation(id), retry: false });
  const chat = useChat(id);

  if (conv.error instanceof ApiError && conv.error.status === 404) return <NotFound />;
  const archived = !!conv.data?.archived_at;
  const stopping = chat.live?.phase === "stopping";

  return (
    <>
      <header className="flex items-center justify-between gap-gutter-md py-gutter-md pl-16 pr-page-margin md:pl-page-margin">
        <h1 className="truncate font-title text-title-md text-on-surface">{conv.data?.title ?? "Chat"}</h1>
        <span className="shrink-0 text-label-sm text-on-surface-variant" aria-live="polite">
          {chat.busy ? "Generating response…" : `${chat.messages.length} message${chat.messages.length === 1 ? "" : "s"}`}
        </span>
      </header>

      {chat.loading && !chat.live ? (
        <div className="flex flex-1 items-center justify-center text-label-sm text-on-surface-variant" role="status">
          Loading conversation…
        </div>
      ) : chat.loadError ? (
        <div className="flex flex-1 flex-col items-center justify-center gap-gutter-md" role="alert">
          <p className="text-body-md text-on-surface-variant">Could not load this conversation.</p>
          <button type="button" onClick={() => chat.refetch()} className="btn-secondary">
            Retry
          </button>
        </div>
      ) : (
        <Transcript messages={chat.messages} live={chat.live} typed={chat.typed} blocksReady={chat.blocksReady} recovering={chat.recovering} onFollowUp={(q) => void chat.send(q)} />
      )}

      <div className=" bg-surface px-page-margin py-gutter-lg">
        <div className="mx-auto flex max-w-3xl flex-col gap-gutter-sm">
          {chat.notice && (
            <p role="alert" className="flex items-start justify-between gap-gutter-md rounded bg-surface-container px-gutter-md py-gutter-sm text-label-lg text-warning">
              <span>{chat.notice}</span>
              <button type="button" onClick={chat.dismissNotice} className="text-on-surface-variant underline">
                Dismiss
              </button>
            </p>
          )}
          {archived && <p className="text-label-sm text-on-surface-variant">This chat is archived. Restore it in Settings to continue.</p>}
          <Composer busy={chat.busy} stopping={stopping} disabled={archived || (chat.loading && !chat.live)} onSend={(t) => chat.send(t)} onStop={chat.recovering ? undefined : chat.stop} />
        </div>
      </div>
    </>
  );
}
