import React from 'react';
import { CheckCircle2, Info, X, AlertCircle } from 'lucide-react';
import type { ToastMessage } from '../hooks/useToast';

export interface ToastHostProps {
  readonly toasts: readonly ToastMessage[];
  readonly onDismiss: (id: number) => void;
}

export const ToastHost: React.FC<ToastHostProps> = ({ toasts, onDismiss }) => {
  if (toasts.length === 0) return null;

  return (
    <div
      aria-live="polite"
      className="pointer-events-none fixed bottom-20 right-4 z-50 flex max-w-sm flex-col gap-2 md:bottom-5"
    >
      {toasts.map((toast) => {
        const toneStyles =
          toast.tone === 'success'
            ? 'border-stock/40 bg-surface text-ink dark:border-stock/40 dark:bg-surface dark:text-ink'
            : toast.tone === 'error'
              ? 'border-danger/40 bg-surface text-danger dark:border-danger/40 dark:bg-surface dark:text-danger'
              : 'border-hairline bg-surface text-ink dark:border-hairline dark:bg-surface dark:text-ink';
        return (
          <div
            key={toast.id}
            className={`pointer-events-auto flex items-center gap-2.5 rounded-theme-card border px-4 py-2.5 text-sm shadow-theme-card backdrop-blur-xl ${toneStyles}`}
          >
            {toast.tone === 'success' ? (
              <CheckCircle2 className="h-4 w-4 shrink-0 text-stock dark:text-stock" />
            ) : toast.tone === 'error' ? (
              <AlertCircle className="h-4 w-4 shrink-0 text-danger dark:text-danger" />
            ) : (
              <Info className="h-4 w-4 shrink-0 text-accent dark:text-accent" />
            )}
            <span className="min-w-0 flex-1 break-words text-xs font-medium sm:text-sm">
              {toast.text}
            </span>
            <button
              type="button"
              onClick={() => onDismiss(toast.id)}
              aria-label="關閉提示"
              className="rounded-full p-0.5 text-ink-muted hover:text-ink dark:text-ink-muted dark:hover:text-ink"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        );
      })}
    </div>
  );
};

export default ToastHost;
