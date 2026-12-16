"use client";

import { CheckCircle2, AlertCircle, X } from "lucide-react";

export interface ToastMessage {
  id: number;
  kind: "success" | "error";
  text: string;
}

interface ToastProps {
  toast: ToastMessage | null;
  onDismiss: () => void;
}

export function Toast({ toast, onDismiss }: ToastProps) {
  if (!toast) {
    return null;
  }
  const isSuccess = toast.kind === "success";
  return (
    <div
      data-testid="toast"
      role="status"
      aria-live="polite"
      className={`fixed bottom-5 right-5 z-50 flex max-w-md items-center gap-3 rounded-card border px-4 py-3 text-sm shadow-xl ${
        isSuccess
          ? "border-success/40 bg-surface text-text-primary"
          : "border-danger/40 bg-surface text-danger"
      }`}
    >
      {isSuccess ? (
        <CheckCircle2 className="h-4 w-4 shrink-0 text-success" />
      ) : (
        <AlertCircle className="h-4 w-4 shrink-0 text-danger" />
      )}
      <span className="flex-1 text-text-primary">{toast.text}</span>
      <button
        type="button"
        onClick={onDismiss}
        aria-label="Dismiss notification"
        className="rounded p-1 text-text-muted hover:bg-white/10 hover:text-text-primary"
      >
        <X className="h-3.5 w-3.5" />
      </button>
    </div>
  );
}
