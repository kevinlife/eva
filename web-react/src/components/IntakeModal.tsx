import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  FolderInput,
  HardDrive,
  Image as ImageIcon,
  Loader2,
  Trash2,
  X,
  XCircle,
} from 'lucide-react';
import { fetchIntakePreview, fetchTransferJob, submitVideoIntake } from '../api/client';
import { formatBytes } from '../data/mockData';
import type { IntakePreviewResponse, TransferJobItem } from '../types/eva';

export interface IntakeModalProps {
  readonly videoId: number | null;
  readonly onClose: () => void;
  readonly onCompleted: (job: TransferJobItem) => void;
  readonly onGoToJobs?: () => void;
}

export const IntakeModal: React.FC<IntakeModalProps> = ({
  videoId,
  onClose,
  onCompleted,
  onGoToJobs,
}) => {
  const [preview, setPreview] = useState<IntakePreviewResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedPaths, setSelectedPaths] = useState<string[]>([]);
  const [cleanupSource, setCleanupSource] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [activeJob, setActiveJob] = useState<TransferJobItem | null>(null);

  useEffect(() => {
    if (videoId === null) {
      setPreview(null);
      setError(null);
      setSelectedPaths([]);
      setCleanupSource(true);
      setActiveJob(null);
      setSubmitting(false);
      return;
    }

    let cancelled = false;
    setLoading(true);
    setError(null);
    setActiveJob(null);
    fetchIntakePreview(videoId)
      .then((res) => {
        if (cancelled) return;
        setPreview(res);
        const autoSelected = res.candidates
          .filter((c) => !c.has_incomplete && c.move_file_count > 0)
          .map((c) => c.source_rel_path);
        setSelectedPaths(autoSelected);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : '無法載入入庫預覽');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [videoId]);

  useEffect(() => {
    if (!activeJob) return;
    if (activeJob.status !== 'queued' && activeJob.status !== 'running') return;

    const timer = window.setInterval(() => {
      fetchTransferJob(activeJob.job_id)
        .then((next) => {
          setActiveJob(next);
          if (next.status === 'completed') {
            window.clearInterval(timer);
            onCompleted(next);
          } else if (next.status === 'failed' || next.status === 'interrupted') {
            window.clearInterval(timer);
          }
        })
        .catch(() => {});
    }, 1500);

    return () => window.clearInterval(timer);
  }, [activeJob, onCompleted]);

  if (videoId === null) return null;

  const togglePath = (rel: string) => {
    setSelectedPaths((prev) =>
      prev.includes(rel) ? prev.filter((p) => p !== rel) : [...prev, rel]
    );
  };

  const selectedCandidates =
    preview?.candidates.filter((c) => selectedPaths.includes(c.source_rel_path)) || [];
  const totalSelectedFiles = selectedCandidates.reduce((s, c) => s + c.move_file_count, 0);
  const totalSelectedBytes = selectedCandidates.reduce((s, c) => s + c.move_total_bytes, 0);
  const canConfirm =
    Boolean(preview?.inbox_exists) &&
    Boolean(preview?.target_mounted) &&
    selectedCandidates.length > 0 &&
    selectedCandidates.every((c) => !c.has_incomplete && c.move_file_count > 0) &&
    !submitting;

  const handleConfirm = async () => {
    if (!preview || !canConfirm) return;
    setSubmitting(true);
    setError(null);
    try {
      const job = await submitVideoIntake(preview.video_id, {
        source_rel_paths: selectedPaths,
        cleanup_source: cleanupSource,
      });
      setActiveJob(job);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : '送出入庫任務失敗');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="作品入庫確認"
      className="fixed inset-0 z-50 flex items-center justify-center bg-canvas/70 p-4 backdrop-blur-sm dark:bg-canvas/80"
      onClick={onClose}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="flex max-h-[90dvh] w-full max-w-2xl flex-col overflow-hidden rounded-theme-card border border-hairline bg-surface shadow-2xl dark:border-hairline dark:bg-surface"
      >
        {/* 標頭 */}
        <div className="flex items-center justify-between gap-3 border-b border-hairline px-5 py-4 dark:border-hairline">
          <div className="flex items-center gap-2.5">
            <FolderInput className="h-5 w-5 text-accent dark:text-accent" />
            <div>
              <h2 className="font-display text-base font-bold text-ink dark:text-ink">
                入庫確認
                {preview ? ` · ${preview.canonical_code}` : ''}
              </h2>
              <p className="text-[11px] text-ink-muted dark:text-ink-muted">
                完整 SHA-256 重讀校驗搬移，封面自動分離歸檔至 EVA_COVERS
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="關閉入庫視窗"
            className="tactile-press flex h-8 w-8 items-center justify-center rounded-theme-pill border border-hairline bg-subtle text-ink-muted hover:text-ink dark:border-hairline dark:bg-subtle dark:text-ink-muted"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* 主體 */}
        <div className="flex-1 space-y-4 overflow-y-auto p-5 text-xs">
          {loading && (
            <div className="flex items-center justify-center gap-2 py-12 text-ink-muted dark:text-ink-muted">
              <Loader2 className="h-4 w-4 animate-spin" />
              <span>正在掃描下載目錄並比對番號…</span>
            </div>
          )}

          {error && (
            <div className="rounded-theme-input border border-danger/40 bg-danger-soft px-3.5 py-2.5 text-danger dark:border-danger/40 dark:bg-danger-soft dark:text-danger">
              {error}
            </div>
          )}

          {/* 任務執行中 / 完成進度視圖 */}
          {activeJob && (
            <div className="space-y-3 rounded-theme-input border border-hairline bg-subtle/45 p-4 dark:border-hairline dark:bg-subtle/45">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 font-semibold text-ink dark:text-ink">
                  {activeJob.status === 'completed' ? (
                    <CheckCircle2 className="h-4 w-4 text-stock dark:text-stock" />
                  ) : activeJob.status === 'failed' || activeJob.status === 'interrupted' ? (
                    <XCircle className="h-4 w-4 text-danger dark:text-danger" />
                  ) : (
                    <Loader2 className="h-4 w-4 animate-spin text-accent dark:text-accent" />
                  )}
                  <span>
                    任務 #{activeJob.job_id} · {activeJob.phase || activeJob.status}
                  </span>
                </div>
                <span className="font-mono text-[11px] font-semibold tabular-nums text-ink-muted dark:text-ink-muted">
                  {activeJob.progress_pct.toFixed(1)}%
                </span>
              </div>

              <div className="h-2.5 w-full overflow-hidden rounded-theme-pill bg-hairline/70 dark:bg-hairline/70">
                <div
                  className={`h-full rounded-theme-pill transition-all duration-300 ${
                    activeJob.status === 'completed'
                      ? 'bg-stock dark:bg-stock'
                      : activeJob.status === 'failed' || activeJob.status === 'interrupted'
                        ? 'bg-danger dark:bg-danger'
                        : 'bg-accent dark:bg-accent'
                  }`}
                  style={{ width: `${Math.min(100, Math.max(0, activeJob.progress_pct))}%` }}
                />
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] tabular-nums text-ink-muted dark:text-ink-muted">
                <span>
                  {formatBytes(activeJob.transferred_bytes)} / {formatBytes(activeJob.total_bytes)}
                  （{activeJob.completed_files}/{activeJob.total_files} 檔）
                </span>
                {activeJob.speed_mbps !== null && (
                  <span>{activeJob.speed_mbps.toFixed(2)} MB/s</span>
                )}
              </div>

              {activeJob.current_file && (
                <div className="break-all font-mono text-[11px] text-ink-muted dark:text-ink-muted">
                  處理中：{activeJob.current_file}
                </div>
              )}

              {activeJob.result_summary && (
                <div className="rounded-theme-input bg-stock-soft px-3 py-2 text-stock dark:bg-stock-soft dark:text-stock">
                  {activeJob.result_summary}
                  {activeJob.cover_action ? `｜${activeJob.cover_action}` : ''}
                </div>
              )}

              {activeJob.error_message && (
                <div className="rounded-theme-input bg-danger-soft px-3 py-2 text-danger dark:bg-danger-soft dark:text-danger">
                  {activeJob.error_message}
                </div>
              )}
            </div>
          )}

          {/* 預覽內容 */}
          {!loading && !activeJob && preview && (
            <>
              {/* 目標儲存池資訊 */}
              <div className="rounded-theme-input border border-hairline bg-subtle/45 p-3.5 dark:border-hairline dark:bg-subtle/45">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <HardDrive className="h-4 w-4 text-accent dark:text-accent" />
                    <span className="font-mono font-bold text-ink dark:text-ink">
                      {preview.target_root_code}
                    </span>
                    <span className="font-mono text-[11px] text-ink-muted dark:text-ink-muted">
                      {preview.target_dir_rel}/
                    </span>
                  </div>
                  <span
                    className={`inline-flex items-center gap-1 rounded-theme-pill px-2 py-0.5 text-[10px] font-semibold ${
                      preview.target_mounted
                        ? 'bg-stock-soft text-stock dark:bg-stock-soft dark:text-stock'
                        : 'bg-danger-soft text-danger dark:bg-danger-soft dark:text-danger'
                    }`}
                  >
                    {preview.target_mounted ? (
                      <>
                        <CheckCircle2 className="h-3 w-3" />
                        目標在線
                      </>
                    ) : (
                      <>
                        <XCircle className="h-3 w-3" />
                        目標離線
                      </>
                    )}
                  </span>
                </div>
                <div className="mt-1.5 break-all font-mono text-[11px] text-ink-muted dark:text-ink-muted">
                  封面歸檔池：EVA_COVERS / {preview.cover_target_dir_rel}/
                  {preview.has_existing_cover
                    ? '（保留既有主封面）'
                    : preview.web_cover_url
                      ? '（來源無圖時將嘗試補抓遠端封面）'
                      : ''}
                </div>
              </div>

              {!preview.inbox_exists && (
                <div className="rounded-theme-input border border-danger/40 bg-danger-soft px-3.5 py-2.5 text-danger dark:border-danger/40 dark:bg-danger-soft dark:text-danger">
                  無法存取下載來源目錄：{preview.inbox_dir}
                  {preview.inbox_error ? `（${preview.inbox_error}）` : ''}
                </div>
              )}

              {/* 候選項目清單 */}
              {preview.inbox_exists && preview.candidates.length === 0 && (
                <div className="rounded-theme-input border border-dashed border-hairline bg-subtle/30 p-6 text-center text-ink-muted dark:border-hairline dark:bg-subtle/30 dark:text-ink-muted">
                  在 {preview.inbox_dir} 下找不到符合番號 <span className="font-mono font-semibold text-ink dark:text-ink">{preview.canonical_code}</span> 的目錄或影片檔。
                </div>
              )}

              {preview.candidates.length > 0 && (
                <div className="space-y-2.5">
                  <div className="font-semibold text-ink dark:text-ink">
                    偵測到 {preview.candidates.length} 個符合來源（目錄／散檔）
                  </div>
                  {preview.candidates.map((cand) => {
                    const checked = selectedPaths.includes(cand.source_rel_path);
                    return (
                      <label
                        key={cand.source_rel_path}
                        className={`block cursor-pointer rounded-theme-input border p-3 transition-colors ${
                          cand.has_incomplete
                            ? 'border-danger/40 bg-danger-soft/40 dark:border-danger/40 dark:bg-danger-soft/40'
                            : checked
                              ? 'border-accent/60 bg-accent-soft/35 dark:border-accent/60 dark:bg-accent-soft/35'
                              : 'border-hairline bg-subtle/30 hover:border-accent/40 dark:border-hairline dark:bg-subtle/30'
                        }`}
                      >
                        <div className="flex items-start gap-2.5">
                          <input
                            type="checkbox"
                            checked={checked}
                            disabled={cand.has_incomplete || cand.move_file_count === 0}
                            onChange={() => togglePath(cand.source_rel_path)}
                            className="mt-0.5 h-4 w-4 accent-accent"
                          />
                          <div className="min-w-0 flex-1 space-y-1.5">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span className="break-all font-mono font-semibold text-ink dark:text-ink">
                                [{cand.kind === 'directory' ? '目錄' : '散檔'}] {cand.source_rel_path}
                              </span>
                              <span className="font-mono text-[11px] tabular-nums text-ink-muted dark:text-ink-muted">
                                {cand.move_file_count} 檔 · {formatBytes(cand.move_total_bytes)}
                              </span>
                            </div>

                            {cand.has_incomplete && (
                              <div className="flex items-center gap-1.5 text-[11px] font-medium text-danger dark:text-danger">
                                <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                                <span>
                                  偵測到未完成下載檔，已鎖定禁止入庫：{cand.incomplete_files.join('、')}
                                </span>
                              </div>
                            )}

                            <div className="space-y-1 text-[11px] text-ink-muted dark:text-ink-muted">
                              {cand.nas_files.map((f) => (
                                <div key={f.rel_path} className="flex items-center justify-between gap-2">
                                  <span className="truncate font-mono">→ {preview.target_root_code}：{f.name}</span>
                                  <span className="shrink-0 font-mono tabular-nums">{formatBytes(f.size_bytes)}</span>
                                </div>
                              ))}
                              {cand.cover_files.map((f) => (
                                <div key={f.rel_path} className="flex items-center justify-between gap-2 text-stock dark:text-stock">
                                  <span className="inline-flex min-w-0 items-center gap-1 truncate font-mono">
                                    <ImageIcon className="h-3 w-3 shrink-0" />
                                    <span className="truncate">→ EVA_COVERS：{f.name}</span>
                                  </span>
                                  <span className="shrink-0 font-mono tabular-nums">{formatBytes(f.size_bytes)}</span>
                                </div>
                              ))}
                              {cand.junk_files.length > 0 && (
                                <div className="text-[11px] text-ink-muted/80 dark:text-ink-muted/80">
                                  略過雜檔 {cand.junk_files.length} 筆：
                                  {cand.junk_files.slice(0, 4).map((j) => j.name).join('、')}
                                  {cand.junk_files.length > 4 ? ' …' : ''}
                                </div>
                              )}
                            </div>
                          </div>
                        </div>
                      </label>
                    );
                  })}

                  {/* 來源清理選項 */}
                  <label className="flex cursor-pointer items-center gap-2 rounded-theme-input border border-hairline bg-subtle/35 px-3 py-2.5 text-ink dark:border-hairline dark:bg-subtle/35 dark:text-ink">
                    <input
                      type="checkbox"
                      checked={cleanupSource}
                      onChange={(e) => setCleanupSource(e.target.checked)}
                      className="h-4 w-4 accent-accent"
                    />
                    <Trash2 className="h-3.5 w-3.5 text-ink-muted dark:text-ink-muted" />
                    <span>入庫成功後刪除來源空目錄／殘留雜檔</span>
                  </label>
                </div>
              )}
            </>
          )}
        </div>

        {/* 底部操作列 */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-hairline bg-subtle/30 px-5 py-3.5 dark:border-hairline dark:bg-subtle/30">
          {!activeJob ? (
            <>
              <span className="font-mono text-[11px] tabular-nums text-ink-muted dark:text-ink-muted">
                已選 {selectedCandidates.length} 項 · {totalSelectedFiles} 檔 ·{' '}
                {formatBytes(totalSelectedBytes)}
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={onClose}
                  className="tactile-press rounded-theme-pill border border-hairline bg-surface px-4 py-1.5 text-xs font-medium text-ink dark:border-hairline dark:bg-surface dark:text-ink"
                >
                  放棄
                </button>
                <button
                  type="button"
                  disabled={!canConfirm}
                  onClick={handleConfirm}
                  className="tactile-press inline-flex items-center gap-1.5 rounded-theme-pill bg-accent px-4 py-1.5 text-xs font-semibold text-white shadow-theme-btn disabled:cursor-not-allowed disabled:opacity-50 dark:bg-accent dark:text-canvas"
                >
                  {submitting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                  <span>確認入庫</span>
                </button>
              </div>
            </>
          ) : (
            <>
              <span className="text-[11px] text-ink-muted dark:text-ink-muted">
                關閉視窗不會中斷背景搬移任務。
              </span>
              <div className="flex items-center gap-2">
                {onGoToJobs && (
                  <button
                    type="button"
                    onClick={() => {
                      onGoToJobs();
                      onClose();
                    }}
                    className="tactile-press rounded-theme-pill border border-hairline bg-surface px-3.5 py-1.5 text-xs font-medium text-ink hover:border-accent/50 dark:border-hairline dark:bg-surface dark:text-ink"
                  >
                    前往搬移任務
                  </button>
                )}
                <button
                  type="button"
                  onClick={onClose}
                  className="tactile-press rounded-theme-pill bg-accent px-4 py-1.5 text-xs font-semibold text-white shadow-theme-btn dark:bg-accent dark:text-canvas"
                >
                  {activeJob.status === 'completed' ? '完成' : '背景執行'}
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
};

export default IntakeModal;
