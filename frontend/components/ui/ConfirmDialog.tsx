"use client";

import { useEffect, useRef } from "react";

/** Modal confirmation built on <dialog>: focus is trapped, Esc closes, focus returns to the opener. */
export function ConfirmDialog({
  open,
  title,
  body,
  confirmLabel,
  busy,
  onConfirm,
  onCancel,
}: {
  open: boolean;
  title: string;
  body: string;
  confirmLabel: string;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const opener = useRef<Element | null>(null);

  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) {
      opener.current = document.activeElement;
      d.showModal();
    } else if (!open && d.open) {
      d.close();
      (opener.current as HTMLElement | null)?.focus?.();
    }
  }, [open]);

  return (
    <dialog
      ref={ref}
      aria-labelledby="confirm-title"
      onCancel={(e) => {
        e.preventDefault();
        onCancel();
      }}
      className="m-auto w-[min(92vw,26rem)] rounded-md border border-outline-variant bg-surface-container p-gutter-xl text-on-surface backdrop:bg-black/60"
    >
      <h2 id="confirm-title" className="font-title text-title-lg">
        {title}
      </h2>
      <p className="mt-gutter-sm text-body-md text-on-surface-variant">{body}</p>
      <div className="mt-gutter-xl flex justify-end gap-gutter-sm">
        <button type="button" onClick={onCancel} className="btn-secondary" autoFocus>
          Cancel
        </button>
        <button type="button" onClick={onConfirm} disabled={busy} className="rounded border border-error-container bg-error-container px-gutter-lg py-gutter-sm text-label-lg text-on-error-container transition-colors duration-state-change hover:brightness-110 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-error disabled:opacity-50">
          {busy ? "Deleting…" : confirmLabel}
        </button>
      </div>
    </dialog>
  );
}
