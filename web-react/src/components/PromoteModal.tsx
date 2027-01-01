import React, { useEffect, useState } from 'react';
import { AlertTriangle, ArrowRight, Sparkles, X } from 'lucide-react';
import { executePromote, fetchPromotePreview } from '../api/client';
import { SEARCH_PLACEHOLDERS, formatBytes } from '../data/mockData';
import type { PromotePreviewResponse } from '../types/eva';

export interface PromoteModalProps {
  readonly videoId: number | null;
  readonly onClose: () => void;
  readonly onPromoted: (targetVideoId: number, canonicalCode: string, merged: boolean) => void;
}

export const PromoteModal: React.FC<PromoteModalProps> = ({
  videoId,
  onClose,
  onPromoted,
}) => {
  const [codeInput, setCodeInput] = useState('');
  const [performDiskMove, setPerformDiskMove] = useState(false);
  const [note, setNote] = useState('');
  const [preview, setPreview] = useState<PromotePreviewResponse | null>(null);
  const [loadingPreview, setLoadingPreview] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setCodeInput('');
    setPerformDiskMove(false);
    setNote('');
    setPreview(null);
    setError(null);
  }, [videoId]);

  useEffect(() => {
    if (videoId === null) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [videoId, onClose]);

  if (videoId === null) return null;

  const handlePreview = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!codeInput.trim()) return;
    setLoadingPreview(true);
    setError(null);
    try {
      const res = await fetchPromotePreview(videoId, codeInput.trim());
      setPreview(res);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : '預覽失敗');
      setPreview(null);
    } finally {
      setLoadingPreview(false);
    }
  };

  const handleConfirm = async () => {
    if (!preview) return;
    setSubmitting(true);
    setError(null);
    try {
      const res = await executePromote(videoId, {
        code: preview.canonical_code,
        perform_disk_move: performDiskMove,
        note: note.trim() || undefined,
      });
      onPromoted(res.target_video_id, res.canonical_code, res.merged);
      onClose();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : '轉正執行失敗');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="待識別作品轉正歸檔"
      className="fixed inset-0 z-50 flex items-center justify-center bg-canvas/70 p-4 backdrop-blur-sm dark:bg-canvas/80"
      onClick={onClose}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-lg space-y-4 rounded-theme-card border border-hairline bg-surface p-5 shadow-2xl dark:border-hairline dark:bg-surface"
      >
        <div className="flex items-center justify-between gap-2">
          <h2 className="inline-flex items-center gap-2 font-display text-base font-bold text-ink dark:text-ink">
            <Sparkles className="h-4 w-4 text-accent dark:text-accent" />
            <span>待識別轉正歸檔（作品 #{videoId}）</span>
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

        <form onSubmit={handlePreview} className="flex gap-2">
          <input
            type="text"
            value={codeInput}
            onChange={(e) => setCodeInput(e.target.value)}
            placeholder={SEARCH_PLACEHOLDERS.promoteCode}
            className="flex-1 rounded-theme-input border border-hairline bg-subtle px-3.5 py-2 font-mono text-sm text-ink focus:border-accent focus:outline-none dark:border-hairline dark:bg-subtle dark:text-ink"
          />
          <button
            type="submit"
            disabled={loadingPreview || !codeInput.trim()}
            className="tactile-press rounded-theme-pill bg-accent px-4 py-2 text-xs font-semibold text-white shadow-theme-btn disabled:opacity-50 dark:bg-accent dark:text-canvas"
          >
            {loadingPreview ? '解析中…' : '預覽計畫'}
          </button>
        </form>

        {error && (
          <div className="rounded-theme-input border border-danger/40 bg-danger-soft px-3 py-2 text-xs text-danger dark:border-danger/40 dark:bg-danger-soft dark:text-danger">
            {error}
          </div>
        )}

        {preview && (
          <div className="space-y-3 rounded-theme-card border border-hairline bg-subtle/60 p-4 text-xs dark:border-hairline dark:bg-subtle/60">
            <div className="flex items-center justify-between">
              <span className="text-ink-muted dark:text-ink-muted">正規化標準番號</span>
              <span className="font-mono text-sm font-bold text-accent dark:text-accent">
                {preview.canonical_code}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-ink-muted dark:text-ink-muted">目標歸檔資料夾</span>
              <span className="font-mono text-ink dark:text-ink">
                {preview.dst_root_code}/{preview.target_dir_rel}
              </span>
            </div>

            {preview.will_merge && preview.merge_target && (
              <div className="flex items-start gap-2 rounded-theme-input border border-gold/40 bg-gold-soft p-2.5 text-ink dark:border-gold/40 dark:bg-gold-soft dark:text-ink">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-gold dark:text-gold" />
                <div>
                  資料庫已存在 <strong>{preview.canonical_code}</strong>（作品 #
                  {preview.merge_target.video_id}），轉正將安全合併實體檔案、歷史位置與磁力，並記錄至{' '}
                  <code>video_merge_log</code>。
                </div>
              </div>
            )}

            {preview.moves.length > 0 && (
              <div className="space-y-1.5">
                <div className="font-medium text-ink-muted dark:text-ink-muted">
                  預計處理檔案（{preview.moves.length}）
                </div>
                <div className="max-h-36 space-y-1.5 overflow-y-auto">
                  {preview.moves.map((mv) => (
                    <div
                      key={mv.file_id}
                      className="rounded-theme-input border border-hairline bg-surface p-2 font-mono text-[11px] dark:border-hairline dark:bg-surface"
                    >
                      <div className="break-all text-ink-muted dark:text-ink-muted">
                        [{mv.src_root_code}] {mv.src_relative_path}
                      </div>
                      <div className="mt-0.5 flex items-center gap-1 break-all text-ink dark:text-ink">
                        <ArrowRight className="h-3 w-3 shrink-0 text-accent" />
                        <span>
                          [{mv.dst_root_code}] {mv.dst_relative_path} ({formatBytes(mv.size_bytes)})
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <label className="flex items-center gap-2 text-ink dark:text-ink">
              <input
                type="checkbox"
                checked={performDiskMove}
                onChange={(e) => setPerformDiskMove(e.target.checked)}
                className="accent-accent"
              />
              <span>同時執行 NAS 實體磁碟安全搬移（不勾選則僅更新資料庫歸檔）</span>
            </label>

            <input
              type="text"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="選填轉正備註…"
              className="w-full rounded-theme-input border border-hairline bg-surface px-3 py-1.5 text-xs text-ink focus:border-accent focus:outline-none dark:border-hairline dark:bg-surface dark:text-ink"
            />

            <div className="flex justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={onClose}
                className="rounded-theme-pill border border-hairline bg-surface px-3 py-1.5 text-xs font-medium text-ink-muted dark:border-hairline dark:bg-surface dark:text-ink-muted"
              >
                取消
              </button>
              <button
                type="button"
                disabled={submitting}
                onClick={handleConfirm}
                className="tactile-press rounded-theme-pill bg-accent px-4 py-1.5 text-xs font-semibold text-white shadow-theme-btn disabled:opacity-50 dark:bg-accent dark:text-canvas"
              >
                {submitting ? '執行中…' : preview.will_merge ? '確認轉正並合併' : '確認轉正歸檔'}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

export default PromoteModal;
