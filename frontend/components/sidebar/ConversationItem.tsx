"use client";

import { useEffect, useRef, useState } from "react";
import { Archive, MoreHorizontal, Pencil, Trash2 } from "lucide-react";
import type { Conversation } from "@/types/api";

export function ConversationItem({
  conversation,
  active,
  onOpen,
  onRename,
  onArchive,
  onDelete,
}: {
  conversation: Conversation;
  active: boolean;
  onOpen: () => void;
  onRename: (title: string) => Promise<unknown>;
  onArchive: () => Promise<unknown>;
  onDelete: () => void;
}) {
  const [menu, setMenu] = useState(false);
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState(conversation.title);
  const [error, setError] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!menu) return;
    const close = (e: MouseEvent) => !menuRef.current?.contains(e.target as Node) && setMenu(false);
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setMenu(false);
        trigger.current?.focus();
      }
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
    };
  }, [menu]);

  const commit = async () => {
    const next = title.trim();
    if (!next || next === conversation.title) {
      setTitle(conversation.title);
      setEditing(false);
      return;
    }
    try {
      await onRename(next);
      setEditing(false);
    } catch {
      setError(true);
    }
  };

  if (editing) {
    return (
      <div className="px-gutter-xs">
        <label className="sr-only" htmlFor={`rename-${conversation.id}`}>Rename chat</label>
        <input
          id={`rename-${conversation.id}`}
          autoFocus
          value={title}
          maxLength={200}
          aria-invalid={error || undefined}
          onChange={(e) => {
            setTitle(e.target.value);
            setError(false);
          }}
          onBlur={() => void commit()}
          onKeyDown={(e) => {
            if (e.key === "Enter") void commit();
            if (e.key === "Escape") {
              setTitle(conversation.title);
              setEditing(false);
            }
          }}
          className="w-full rounded border border-primary bg-surface-container px-gutter-sm py-gutter-xs text-label-lg text-on-surface focus:outline-none"
        />
        {error && <p className="px-gutter-xs pt-gutter-xs text-label-sm text-error">Could not rename.</p>}
      </div>
    );
  }

  return (
    <div className={`group relative flex items-center rounded ${active ? "bg-surface-container-highest" : "hover:bg-surface-container-high"}`}>
      <button
        type="button"
        onClick={onOpen}
        aria-current={active ? "page" : undefined}
        className={`min-w-0 flex-1 truncate rounded px-gutter-sm py-gutter-sm text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${active ? "text-label-lg text-on-surface" : "text-body-md text-on-surface-variant hover:text-on-surface"}`}
      >
        {conversation.title}
      </button>
      <div ref={menuRef} className="relative">
        <button
          ref={trigger}
          type="button"
          aria-label={`Actions for ${conversation.title}`}
          aria-haspopup="menu"
          aria-expanded={menu}
          onClick={() => setMenu((m) => !m)}
          className="icon-btn mr-gutter-xs opacity-0 focus-visible:opacity-100 group-focus-within:opacity-100 group-hover:opacity-100 [@media(hover:none)]:opacity-100"
        >
          <MoreHorizontal size={16} aria-hidden />
        </button>
        {menu && (
          <div role="menu" className="absolute right-0 top-full z-20 mt-gutter-xs w-40 rounded-md border border-outline-variant bg-surface-container-high p-gutter-xs shadow-lg">
            <MenuItem icon={<Pencil size={14} />} label="Rename" onClick={() => { setMenu(false); setEditing(true); }} />
            <MenuItem icon={<Archive size={14} />} label="Archive" onClick={() => { setMenu(false); void onArchive(); }} />
            <MenuItem icon={<Trash2 size={14} />} label="Delete" danger onClick={() => { setMenu(false); onDelete(); }} />
          </div>
        )}
      </div>
    </div>
  );
}

function MenuItem({ icon, label, onClick, danger }: { icon: React.ReactNode; label: string; onClick: () => void; danger?: boolean }) {
  return (
    <button type="button" role="menuitem" onClick={onClick} className={`flex w-full items-center gap-gutter-sm rounded px-gutter-sm py-gutter-sm text-label-lg hover:bg-surface-container-highest focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${danger ? "text-error" : "text-on-surface"}`}>
      <span aria-hidden>{icon}</span>
      {label}
    </button>
  );
}
