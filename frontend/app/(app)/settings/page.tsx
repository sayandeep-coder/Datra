"use client";

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { useConversationActions, useConversations } from "@/hooks/useConversations";
import { health, logout } from "@/lib/api";
import type { Conversation } from "@/types/api";

export default function SettingsPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const status = useQuery({ queryKey: ["health"], queryFn: health });
  const archived = useConversations("", true);
  const { archive, remove } = useConversationActions();
  const [toDelete, setToDelete] = useState<Conversation | null>(null);
  const items = archived.data?.pages.flatMap((p) => p.items) ?? [];

  return (
    <>
      <header className=" py-gutter-md pl-16 pr-page-margin md:pl-page-margin">
        <h1 className="font-headline text-headline-md text-on-surface">Settings</h1>
      </header>
      <div className="flex-1 overflow-y-auto px-page-margin py-section">
        <div className="mx-auto flex max-w-2xl flex-col gap-section">
          <section className="flex flex-col gap-gutter-lg pb-section">
            <div>
              <h2 className="font-title text-title-lg text-on-surface">Connection</h2>
              <p className="text-body-md text-on-surface-variant">Live status of the Datra backend.</p>
            </div>
            <p className="flex items-center gap-gutter-sm text-body-md text-on-surface" role="status">
              <span className={`h-2 w-2 rounded-full ${status.data?.ok ? "bg-success" : "bg-warning"}`} aria-hidden />
              {status.isLoading ? "Checking…" : status.data?.ok ? "Backend ready" : `Backend ${status.data?.status ?? "unreachable"}`}
            </p>
          </section>

          <section className="flex flex-col gap-gutter-lg pb-section">
            <div>
              <h2 className="font-title text-title-lg text-on-surface">Archived chats</h2>
              <p className="text-body-md text-on-surface-variant">Restore a chat to bring it back to the sidebar, or delete it permanently.</p>
            </div>
            {archived.isLoading ? (
              <p className="text-label-sm text-on-surface-variant" role="status">Loading…</p>
            ) : items.length === 0 ? (
              <p className="text-label-lg text-on-surface-variant">No archived chats.</p>
            ) : (
              <ul className=" rounded-md bg-surface-container">
                {items.map((c) => (
                  <li key={c.id} className="flex items-center justify-between gap-gutter-md px-gutter-lg py-gutter-md">
                    <span className="min-w-0 truncate text-body-md text-on-surface">{c.title}</span>
                    <span className="flex shrink-0 gap-gutter-sm">
                      <button type="button" className="btn-secondary" onClick={() => archive.mutate({ id: c.id, archived: false })}>
                        Restore
                      </button>
                      <button type="button" className="btn-secondary !text-error" onClick={() => setToDelete(c)}>
                        Delete
                      </button>
                    </span>
                  </li>
                ))}
              </ul>
            )}
            {archived.hasNextPage && (
              <button type="button" className="self-start text-label-lg text-primary" onClick={() => archived.fetchNextPage()}>
                Show more
              </button>
            )}
          </section>

          <section>
            <button
              type="button"
              className="btn-secondary"
              onClick={async () => {
                await logout().catch(() => undefined);
                qc.clear();
                router.replace("/login");
              }}
            >
              Sign out
            </button>
          </section>
        </div>
      </div>
      <ConfirmDialog
        open={toDelete !== null}
        title="Delete this chat?"
        body={`“${toDelete?.title ?? ""}” and all its messages will be permanently deleted. This cannot be undone.`}
        confirmLabel="Delete"
        busy={remove.isPending}
        onConfirm={async () => {
          if (toDelete) await remove.mutateAsync(toDelete.id).catch(() => undefined);
          setToDelete(null);
        }}
        onCancel={() => setToDelete(null)}
      />
    </>
  );
}
