import React, { useEffect, useState } from 'react';
import { HardDrive, Play, RefreshCw, ShieldCheck, X } from 'lucide-react';
import type { ScannerStatusResponse } from '../types/eva';

export interface ScanModalProps {
  readonly open: boolean;
  readonly status: ScannerStatusResponse | null;
  readonly submitting: boolean;
  readonly error: string | null;
  readonly onClose: () => void;
  readonly onRefreshStatus: () => void;
  readonly onStartScan: (opts: {
    readonly dry_run: boolean;
    readonly backfill_hash: boolean;
  }) => Promise<void>;
}

export const ScanModal: React.FC<ScanModalProps> = ({
  open,
  status,
  submitting,
  error,
  onClose,
  onRefreshStatus,
  onStartScan,
}) => {
  const [dryRun, setDryRun] = useState(true);
  const [backfillHash, setBackfillHash] = useState(false);

  useEffect(() => {
    if (open) {
      onRefreshStatus();
    }
  }, [open, onRefreshStatus]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open) return null;

  const last = status?.last_result as Record<string, unknown> | null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="NAS 增量掃描控制器"
      className="fixed inset-0 z-50 flex items-center justify-center bg-canvas/70 p-4 backdrop-blur-sm dark:bg-canvas/80"
      onClick={onClose}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-lg space-y-4 rounded-theme-card border border-hairline bg-surface p-5 shadow-2xl dark:border-hairline dark:bg-surface"
      >
        <div className="flex items-center justify-between gap-2">
          <h2 className="inline-flex items-center gap-2 font-display text-base font-bold text-ink dark:text-ink">
            <HardDrive className="h-4 w-4 text-accent dark:text-accent" />
            <span>NAS 增量掃描（AVS A-Z）</span>
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="關閉視窗"
            className="rounded-theme-pill p-1 text-ink-muted hover:text-ink dark:text-ink-muted"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex items-start gap-2 rounded-theme-input border border-stock/35 bg-stock-soft/70 p-3 text-xs text-ink dark:border-stock/35 dark:bg-stock-soft/60 dark:text-ink">
          <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-stock dark:text-stock" />
          <span>
            內建未掛載安全保護（Safety Guard）：若 SPA 儲存池未掛載或掃描結果異常為 0 檔，將自動中止遺失標記，確保歷史位置零誤刪。
          </span>
        </div>

        <div className="space-y-2.5 rounded-theme-card border border-hairline bg-subtle/55 p-4 text-xs dark:border-hairline dark:bg-subtle/55">
          <label className="flex items-center gap-2 text-ink dark:text-ink">
            <input
              type="checkbox"
              checked={dryRun}
              onChange={(e) => setDryRun(e.target.checked)}
              className="accent-accent"
            />
            <span>唯讀預覽模式（Dry-Run，不寫入資料庫，建議先預覽再正式寫入）</span>
          </label>
          <label className="flex items-center gap-2 text-ink dark:text-ink">
            <input
              type="checkbox"
              checked={backfillHash}
              onChange={(e) => setBackfillHash(e.target.checked)}
              className="accent-accent"
            />
            <span>補計算缺失的 quick_hash 指紋（支援跨儲存池手動搬移認領）</span>
          </label>
        </div>

        {error && (
          <div className="rounded-theme-input border border-danger/40 bg-danger-soft px-3 py-2 text-xs text-danger dark:border-danger/40 dark:bg-danger-soft dark:text-danger">
            {error}
          </div>
        )}

        {status?.running && (
          <div className="flex items-center gap-2.5 rounded-theme-input border border-accent/40 bg-accent-soft px-3.5 py-2.5 text-xs font-medium text-accent dark:border-accent/40 dark:bg-accent-soft dark:text-accent">
            <RefreshCw className="h-4 w-4 animate-spin" />
            <span>掃描進行中（開始時間：{status.started_at}）…</span>
          </div>
        )}

        {status?.last_error && (
          <div className="rounded-theme-input border border-danger/40 bg-danger-soft px-3 py-2 text-xs text-danger dark:border-danger/40 dark:bg-danger-soft dark:text-danger">
            上次掃描發生錯誤：{status.last_error}
          </div>
        )}

        {last && !status?.running && (
          <div className="space-y-2 rounded-theme-card border border-hairline bg-subtle/45 p-3.5 text-xs dark:border-hairline dark:bg-subtle/45">
            <div className="font-semibold text-ink dark:text-ink">
              最近一次掃描結果（{last.dry_run ? '唯讀預覽' : '正式寫入'}）
            </div>
            <div className="grid grid-cols-2 gap-2 font-mono text-[11px] tabular-nums text-ink-muted dark:text-ink-muted sm:grid-cols-3">
              <span>掃描檔案：{String(last.disk_files ?? 0)}</span>
              <span>未變動：{String(last.unchanged ?? 0)}</span>
              <span>新增檔案：{String(last.added_files ?? 0)}</span>
              <span>同池搬移：{String(last.moved_same_pool ?? 0)}</span>
              <span>跨池搬移：{String(last.moved_cross_pool ?? 0)}</span>
              <span>消失留痕：{String(last.marked_deleted ?? 0)}</span>
            </div>
          </div>
        )}

        <div className="flex justify-end gap-2 pt-1">
          <button
            type="button"
            onClick={onClose}
            className="rounded-theme-pill border border-hairline bg-subtle px-3.5 py-2 text-xs font-medium text-ink-muted dark:border-hairline dark:bg-subtle dark:text-ink-muted"
          >
            關閉
          </button>
          <button
            type="button"
            disabled={submitting || Boolean(status?.running)}
            onClick={() => onStartScan({ dry_run: dryRun, backfill_hash: backfillHash })}
            className="tactile-press inline-flex items-center gap-1.5 rounded-theme-pill bg-accent px-4 py-2 text-xs font-semibold text-white shadow-theme-btn disabled:opacity-50 dark:bg-accent dark:text-canvas"
          >
            <Play className="h-3.5 w-3.5" />
            <span>{dryRun ? '開始預覽掃描' : '正式寫入掃描'}</span>
          </button>
        </div>
      </div>
    </div>
  );
};

export default ScanModal;
