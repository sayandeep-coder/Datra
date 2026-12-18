"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { LogOut, PanelLeftClose, Plus, Search, Settings } from "lucide-react";
import { Wordmark } from "@/components/ui/Logo";
import { ConversationItem } from "@/components/sidebar/ConversationItem";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { useConversationActions, useConversations } from "@/hooks/useConversations";
import { GROUP_ORDER, dateGroup, type DateGroup } from "@/lib/format";
import { logout } from "@/lib/api";
import type { Conversation } from "@/types/api";

export function Sidebar({ onNavigate, onCollapse }: { onNavigate?: () => void; onCollapse?: () => void }) {
  const router = useRouter();
  const pathname = usePathname();
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  const [toDelete, setToDelete] = useState<Conversation | null>(null);
  const { data, isLoading, error, fetchNextPage, hasNextPage, isFetchingNextPage, refetch } = useConversations(q);
  const { rename, archive, remove } = useConversationActions();
  const activeId = pathname.startsWith("/chat/") ? pathname.split("/")[2] : null;

  useEffect(() => {
    const t = setTimeout(() => setQ(search.trim()), 250);
    return () => clearTimeout(t);
  }, [search]);

  const groups = useMemo(() => {
    const map = new Map<DateGroup, Conversation[]>();
    for (const c of data?.pages.flatMap((p) => p.items) ?? []) {
      const g = dateGroup(c.last_message_at);
      map.set(g, [...(map.get(g) ?? []), c]);
    }
    return GROUP_ORDER.filter((g) => map.has(g)).map((g) => ({ group: g, items: map.get(g)! }));
  }, [data]);

  const go = (href: string) => {
    router.push(href);
    onNavigate?.();
  };

  const confirmDelete = async () => {
    if (!toDelete) return;
    const id = toDelete.id;
    await remove.mutateAsync(id).catch(() => undefined);
    setToDelete(null);
    if (activeId === id) go("/");
  };

  const signOut = async () => {
    await logout().catch(() => undefined);
    qc.clear();
    router.replace("/login");
  };

  return (
    <div className="flex h-full w-full flex-col justify-between bg-surface-container-low">
      <div className="flex min-h-0 flex-col gap-gutter-lg p-gutter-lg">
        <div className="flex items-center justify-between gap-gutter-sm px-gutter-xs">
          <Link href="/" onClick={onNavigate} className="rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary" aria-label="Datra home">
            <Wordmark />
          </Link>
          {onCollapse && (
            <button type="button" onClick={onCollapse} aria-label="Collapse sidebar" className="icon-btn">
              <PanelLeftClose size={18} aria-hidden />
            </button>
          )}
        </div>

        <button type="button" onClick={() => go("/")} className="flex w-full items-center gap-gutter-sm rounded px-gutter-sm py-gutter-sm text-left text-label-lg text-on-surface transition-colors duration-state-change hover:bg-surface-container-high focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary">
          <Plus size={16} className="text-primary" aria-hidden />
          <span className="text-label-lg">New chat</span>
        </button>

        <label className="relative flex items-center">
          <span className="sr-only">Search chats</span>
          <Search size={16} className="pointer-events-none absolute left-3 text-on-surface-variant" aria-hidden />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search chats..."
            className="w-full rounded border-0 bg-surface-container py-gutter-sm pl-9 pr-gutter-md text-label-lg text-on-surface placeholder:text-on-surface-variant focus:outline-none focus:ring-1 focus:ring-primary"
          />
        </label>

        <nav aria-label="Conversations" className="-mx-gutter-xs flex max-h-[calc(100vh-380px)] min-h-24 flex-col gap-gutter-xl overflow-y-auto px-gutter-xs">
          {isLoading && <p className="px-gutter-sm text-label-sm text-on-surface-variant" role="status">Loading chats…</p>}
          {error && (
            <div role="alert" className="px-gutter-sm text-label-sm text-error">
              Could not load chats.{" "}
              <button type="button" onClick={() => refetch()} className="underline">
                Retry
              </button>
            </div>
          )}
          {!isLoading && !error && groups.length === 0 && (
            <p className="px-gutter-sm text-label-sm text-on-surface-variant">{q ? "No chats match your search." : "No conversations yet."}</p>
          )}
          {groups.map(({ group, items }) => (
            <div key={group} className="flex flex-col gap-gutter-sm">
              <span className="px-gutter-sm pb-gutter-xs text-label-sm text-on-surface-variant">{group}</span>
              {items.map((c) => (
                <ConversationItem
                  key={c.id}
                  conversation={c}
                  active={c.id === activeId}
                  onOpen={() => go(`/chat/${c.id}`)}
                  onRename={(title) => rename.mutateAsync({ id: c.id, title })}
                  onArchive={async () => {
                    await archive.mutateAsync({ id: c.id, archived: true });
                    if (activeId === c.id) go("/");
                  }}
                  onDelete={() => setToDelete(c)}
                />
              ))}
            </div>
          ))}
          {hasNextPage && (
            <button type="button" onClick={() => fetchNextPage()} disabled={isFetchingNextPage} className="px-gutter-sm py-gutter-xs text-left text-label-sm text-primary disabled:opacity-50">
              {isFetchingNextPage ? "Loading…" : "Show more"}
            </button>
          )}
        </nav>
      </div>

      <div className="flex flex-col gap-gutter-sm p-gutter-lg">
        <Link
          href="/settings"
          onClick={onNavigate}
          aria-current={pathname === "/settings" ? "page" : undefined}
          className={`flex items-center gap-gutter-sm rounded px-gutter-sm py-gutter-sm text-label-lg transition-colors duration-state-change hover:bg-surface-container-high hover:text-on-surface ${pathname === "/settings" ? "bg-surface-container-highest text-on-surface" : "text-on-surface-variant"}`}
        >
          <Settings size={18} aria-hidden />
          Settings
        </Link>
        <div className="flex items-center gap-gutter-md px-gutter-sm py-gutter-xs">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-primary-container text-label-sm text-on-primary-container" aria-hidden>
            A
          </div>
          <div className="flex min-w-0 flex-1 flex-col">
            <span className="truncate text-label-lg text-on-surface">Administrator</span>
          </div>
          <button type="button" onClick={signOut} aria-label="Sign out" className="icon-btn">
            <LogOut size={16} aria-hidden />
          </button>
        </div>
      </div>

      <ConfirmDialog
        open={toDelete !== null}
        title="Delete this chat?"
        body={`“${toDelete?.title ?? ""}” and all its messages will be permanently deleted. This cannot be undone.`}
        confirmLabel="Delete"
        busy={remove.isPending}
        onConfirm={confirmDelete}
        onCancel={() => setToDelete(null)}
      />
    </div>
  );
}
