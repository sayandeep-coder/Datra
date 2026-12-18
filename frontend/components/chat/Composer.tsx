"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowUp, Square } from "lucide-react";

export const MAX_CHARS = 600;

/** Multiline composer: Enter sends, Shift+Enter adds a line, Stop while generating. The draft stays local to this component. */
export function Composer({
  busy,
  stopping,
  disabled,
  initialDraft = "",
  variant = "dock",
  placeholder,
  footer,
  onSend,
  onStop,
}: {
  busy: boolean;
  stopping?: boolean;
  disabled?: boolean;
  initialDraft?: string;
  variant?: "dock" | "hero";
  placeholder?: string;
  footer?: React.ReactNode;
  onSend: (text: string) => Promise<boolean> | boolean;
  onStop?: () => void;
}) {
  const [text, setText] = useState(initialDraft);
  const ref = useRef<HTMLTextAreaElement>(null);
  const submitting = useRef(false);
  const valid = text.trim().length > 0 && text.length <= MAX_CHARS;

  useEffect(() => {
    const t = ref.current;
    if (!t) return;
    t.style.height = "auto";
    t.style.height = `${Math.min(t.scrollHeight, 200)}px`;
  }, [text]);

  const submit = async () => {
    if (!valid || busy || disabled || submitting.current) return;
    submitting.current = true;
    const value = text;
    setText("");
    try {
      const ok = await onSend(value);
      if (!ok) setText((cur) => cur || value); // failed before the run started: give the text back
    } finally {
      submitting.current = false;
      ref.current?.focus();
    }
  };

  const hero = variant === "hero";
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
      className={`flex w-full flex-col gap-gutter-md rounded-md border border-outline-variant bg-surface-container transition-colors duration-state-change focus-within:border-primary ${hero ? "p-gutter-lg" : "px-gutter-lg py-gutter-md"}`}
    >
      <label htmlFor="composer" className="sr-only">
        Ask Datra about your business data
      </label>
      <textarea
        id="composer"
        ref={ref}
        rows={hero ? 2 : 1}
        value={text}
        maxLength={MAX_CHARS + 50}
        disabled={disabled}
        placeholder={busy ? "Datra is responding…" : (placeholder ?? "Ask a follow-up question…")}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            void submit();
          }
        }}
        className="w-full resize-none border-0 bg-transparent p-0 text-body-lg text-on-surface placeholder:text-on-surface-variant focus:outline-none focus:ring-0 disabled:cursor-not-allowed"
      />
      <div className="flex items-center justify-between gap-gutter-md">
        <div className="min-w-0 text-label-sm text-on-surface-variant">
          {text.length > MAX_CHARS ? <span className="text-error">{text.length}/{MAX_CHARS}: too long</span> : footer}
        </div>
        {busy ? (
          <button type="button" onClick={onStop} disabled={stopping || !onStop} aria-label="Stop generating" className="btn-secondary">
            <Square size={14} className="text-primary" aria-hidden />
            <span className="text-label-sm">{stopping ? "Stopping…" : "Stop"}</span>
          </button>
        ) : (
          <button
            type="submit"
            disabled={!valid || disabled}
            aria-label="Send message"
            className="inline-flex h-8 w-8 items-center justify-center rounded bg-primary text-on-primary transition-colors duration-state-change hover:bg-on-primary-container focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:cursor-not-allowed disabled:opacity-40"
          >
            <ArrowUp size={18} aria-hidden />
          </button>
        )}
      </div>
    </form>
  );
}
