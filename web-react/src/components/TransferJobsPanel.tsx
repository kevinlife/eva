import React, { useCallback, useEffect, useState } from 'react';
import {
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Loader2,
  RefreshCw,
  Search,
  XCircle,
} from 'lucide-react';
import { fetchTransferJobs } from '../api/client';
import { formatBytes } from '../data/mockData';
import type { TransferJobItem, TransferJobStatus, TransferJobsListResponse } from '../types/eva';
import PaginationBar from './PaginationBar';

export interface TransferJobsPanelProps {
  readonly onOpenVideo: (videoId: number) => void;
  readonly onActiveCountChange?: (count: number) => void;
}

const STATUS_BADGES: Record<TransferJobStatus, { readonly label: string; readonly cls: string }> = {
  queued: {
    label: '排隊中',
    cls: 'bg-gold-soft text-gold dark:bg-gold-soft dark:text-gold',
  },
  running: {
    label: '搬移中',
    cls: 'bg-accent-soft text-accent dark:bg-accent-soft dark:text-accent',
  },
  completed: {
    label: '已完成',
    cls: 'bg-stock-soft text-stock dark:bg-stock-soft dark:text-stock',
  },
  failed: {
    label: '失敗',
    cls: 'bg-danger-soft text-danger dark:bg-danger-soft dark:text-danger',
  },
  interrupted: {
    label: '已中斷',
    cls: 'bg-danger-soft text-danger dark:bg-danger-soft dark:text-danger',
  },
};

const FILE_ACTION_LABELS: Record<string, string> = {
  moved_nas: '已搬移至 NAS',
  moved_cover: '已歸檔至 EVA_COVERS',
  downloaded_cover: '已補抓遠端封面',
  skipped_junk: '略過雜檔',
};

export const TransferJobsPanel: React.FC<TransferJobsPanelProps> = ({
  onOpenVideo,
  onActiveCountChange,
}) => {
  const [queryText, setQueryText] = useState('');
  const [appliedQuery, setAppliedQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState<'all' | 'active' | 'completed' | 'failed'>('all');
  const [targetRoot, setTargetRoot] = useState<'all' | 'JCD_AVS' | 'JCD_FC2'>('all');
  const [page, setPage] = useState(1);

  const [data, setData] = useState<TransferJobsListResponse | null>(null);
  const [activeJobs, setActiveJobs] = useState<readonly TransferJobItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expandedJobId, setExpandedJobId] = useState<number | null>(null);

  const loadJobs = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    setError(null);
    try {
      const [listRes, activeRes] = await Promise.all([
        fetchTransferJobs({
          q: appliedQuery,
          status: statusFilter,
          target_root: targetRoot,
          page,
          page_size: 15,
        }),
        fetchTransferJobs({ status: 'active', page: 1, page_size: 20 }),
      ]);
      setData(listRes);
      setActiveJobs(activeRes.items);
      onActiveCountChange?.(activeRes.active_count);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : '無法載入搬移任務清單');
    } finally {
      if (!silent) setLoading(false);
    }
  }, [appliedQuery, statusFilter, targetRoot, page, onActiveCountChange]);

  useEffect(() => {
    loadJobs(false);
  }, [loadJobs]);

  // 有進行中／排隊中任務時每 2 秒自動輪詢
  useEffect(() => {
    if (activeJobs.length === 0) return;
    const timer = window.setInterval(() => {
      loadJobs(true);
    }, 2000);
    return () => window.clearInterval(timer);
  }, [activeJobs.length, loadJobs]);

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setPage(1);
    setAppliedQuery(queryText.trim());
  };

  return (
    <div className="space-y-5">
      {/* 上方區塊：進行中與排隊中工作 */}
      {activeJobs.length > 0 && (
        <section className="rounded-theme-card border border-accent/40 bg-surface p-5 shadow-theme-card dark:border-accent/40 dark:bg-surface">
          <div className="flex items-center justify-between gap-2">
            <h2 className="inline-flex items-center gap-2 font-display text-base font-bold text-ink dark:text-ink">
              <Loader2 className="h-4 w-4 animate-spin text-accent dark:text-accent" />
              <span>進行中與排隊中工作（{activeJobs.length}）</span>
            </h2>
            <span className="text-[11px] text-ink-muted dark:text-ink-muted">每 2 秒自動更新</span>
          </div>

          <div className="mt-3 space-y-3">
            {activeJobs.map((job) => (
              <div
                key={job.job_id}
                className="rounded-theme-input border border-hairline bg-subtle/45 p-3.5 text-xs dark:border-hairline dark:bg-subtle/45"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className={`rounded-theme-pill px-2 py-0.5 text-[10px] font-semibold ${STATUS_BADGES[job.status].cls}`}>
                      {job.phase || STATUS_BADGES[job.status].label}
                    </span>
                    <button
                      type="button"
                      disabled={job.video_id === null}
                      onClick={() => job.video_id !== null && onOpenVideo(job.video_id)}
                      className="font-mono font-bold text-accent hover:underline disabled:text-ink dark:text-accent"
                    >
                      {job.canonical_code}
                    </button>
                    <span className="font-mono text-[11px] text-ink-muted dark:text-ink-muted">
                      → {job.target_root_code} / {job.target_dir_rel}
                    </span>
                  </div>
                  <span className="font-mono text-[11px] font-semibold tabular-nums text-ink dark:text-ink">
                    {job.progress_pct.toFixed(1)}%
                  </span>
                </div>

                <div className="mt-2 h-2 w-full overflow-hidden rounded-theme-pill bg-hairline/70 dark:bg-hairline/70">
                  <div
                    className="h-full rounded-theme-pill bg-accent transition-all duration-300 dark:bg-accent"
                    style={{ width: `${Math.min(100, Math.max(0, job.progress_pct))}%` }}
                  />
                </div>

                <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] tabular-nums text-ink-muted dark:text-ink-muted">
                  <span>
                    {formatBytes(job.transferred_bytes)} / {formatBytes(job.total_bytes)}（
                    {job.completed_files}/{job.total_files} 檔）
                  </span>
                  <span>
                    {job.speed_mbps !== null ? `${job.speed_mbps.toFixed(2)} MB/s` : '-'}
                  </span>
                </div>

                {job.current_file && (
                  <div className="mt-1 break-all font-mono text-[11px] text-ink-muted dark:text-ink-muted">
                    目前檔案：{job.current_file}
                  </div>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      {/* 下方區塊：永久歷史搬移紀錄 */}
      <section className="rounded-theme-card border border-hairline bg-surface p-5 shadow-theme-card dark:border-hairline dark:bg-surface">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="font-display text-base font-bold text-ink dark:text-ink">
              搬移任務與歷史紀錄（永久留存）
            </h2>
            <p className="mt-0.5 text-xs text-ink-muted dark:text-ink-muted">
              記錄於 mv.db（transfer_jobs），隨熱備份一併保存，不會自動清除。
            </p>
          </div>
          <button
            type="button"
            onClick={() => loadJobs(false)}
            className="tactile-press inline-flex items-center gap-1.5 rounded-theme-pill border border-hairline bg-subtle px-3 py-1.5 text-xs font-medium text-ink shadow-theme-btn hover:border-accent/50 dark:border-hairline dark:bg-subtle dark:text-ink"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            <span>重新整理</span>
          </button>
        </div>

        {/* 查詢與篩選列 */}
        <div className="mt-4 space-y-2.5">
          <form onSubmit={handleSearchSubmit} className="flex flex-wrap gap-2">
            <div className="relative min-w-[200px] flex-1">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-muted dark:text-ink-muted" />
              <input
                type="text"
                value={queryText}
                onChange={(e) => setQueryText(e.target.value)}
                placeholder="搜尋番號、來源路徑、目的路徑或錯誤訊息…"
                className="w-full rounded-theme-pill border border-hairline bg-subtle/50 py-1.5 pl-9 pr-3 text-xs text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none dark:border-hairline dark:bg-subtle/50 dark:text-ink"
              />
            </div>
            <button
              type="submit"
              className="tactile-press rounded-theme-pill bg-accent px-4 py-1.5 text-xs font-semibold text-white shadow-theme-btn dark:bg-accent dark:text-canvas"
            >
              查詢
            </button>
          </form>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            {(
              [
                ['all', '全部'],
                ['active', '進行中'],
                ['completed', '已完成'],
                ['failed', '失敗'],
              ] as const
            ).map(([id, label]) => (
              <button
                key={id}
                type="button"
                onClick={() => {
                  setPage(1);
                  setStatusFilter(id);
                }}
                className={`tactile-press rounded-theme-pill px-3 py-1 font-medium transition-colors ${
                  statusFilter === id
                    ? 'bg-accent text-white dark:bg-accent dark:text-canvas'
                    : 'border border-hairline bg-subtle/50 text-ink-muted hover:text-ink dark:border-hairline dark:bg-subtle/50 dark:text-ink-muted'
                }`}
              >
                {label}
              </button>
            ))}

            <span className="mx-1 h-4 w-px bg-hairline dark:bg-hairline" />

            {(
              [
                ['all', '全部池'],
                ['JCD_AVS', 'JCD_AVS'],
                ['JCD_FC2', 'JCD_FC2'],
              ] as const
            ).map(([id, label]) => (
              <button
                key={id}
                type="button"
                onClick={() => {
                  setPage(1);
                  setTargetRoot(id);
                }}
                className={`tactile-press rounded-theme-pill px-3 py-1 font-mono text-[11px] font-medium transition-colors ${
                  targetRoot === id
                    ? 'bg-stock text-white dark:bg-stock dark:text-canvas'
                    : 'border border-hairline bg-subtle/50 text-ink-muted hover:text-ink dark:border-hairline dark:bg-subtle/50 dark:text-ink-muted'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        {error && (
          <div className="mt-4 rounded-theme-input border border-danger/40 bg-danger-soft px-3.5 py-2.5 text-xs text-danger dark:border-danger/40 dark:bg-danger-soft dark:text-danger">
            {error}
          </div>
        )}

        {/* 紀錄清單 */}
        <div className="mt-4 space-y-2.5">
          {loading && !data ? (
            <div className="py-10 text-center text-xs text-ink-muted dark:text-ink-muted">
              載入搬移紀錄中…
            </div>
          ) : data && data.items.length > 0 ? (
            data.items.map((job) => {
              const badge = STATUS_BADGES[job.status];
              const expanded = expandedJobId === job.job_id;
              return (
                <div
                  key={job.job_id}
                  className="rounded-theme-input border border-hairline bg-subtle/40 p-3.5 text-xs dark:border-hairline dark:bg-subtle/40"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-[11px] text-ink-muted dark:text-ink-muted">
                        #{job.job_id}
                      </span>
                      <span className={`inline-flex items-center gap-1 rounded-theme-pill px-2 py-0.5 text-[10px] font-semibold ${badge.cls}`}>
                        {job.status === 'completed' && <CheckCircle2 className="h-3 w-3" />}
                        {(job.status === 'failed' || job.status === 'interrupted') && <XCircle className="h-3 w-3" />}
                        {(job.status === 'queued' || job.status === 'running') && <Clock className="h-3 w-3" />}
                        <span>{badge.label}</span>
                      </span>
                      <button
                        type="button"
                        disabled={job.video_id === null}
                        onClick={() => job.video_id !== null && onOpenVideo(job.video_id)}
                        className="font-mono font-bold text-accent hover:underline disabled:text-ink dark:text-accent"
                      >
                        {job.canonical_code}
                      </button>
                      <span className="font-mono text-[11px] text-ink-muted dark:text-ink-muted">
                        → {job.target_root_code} / {job.target_dir_rel}
                      </span>
                    </div>

                    <button
                      type="button"
                      onClick={() => setExpandedJobId(expanded ? null : job.job_id)}
                      className="tactile-press inline-flex items-center gap-1 rounded-theme-pill border border-hairline bg-surface px-2.5 py-0.5 text-[11px] text-ink-muted hover:text-ink dark:border-hairline dark:bg-surface dark:text-ink-muted"
                    >
                      <span>{expanded ? '收合明細' : '查看明細'}</span>
                      {expanded ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
                    </button>
                  </div>

                  <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-[11px] tabular-nums text-ink-muted dark:text-ink-muted">
                    <span>檔案：{job.completed_files}/{job.total_files}</span>
                    <span>容量：{formatBytes(job.total_bytes)}</span>
                    <span>速率：{job.speed_mbps !== null ? `${job.speed_mbps.toFixed(2)} MB/s` : '-'}</span>
                    <span>耗時：{job.duration_sec !== null ? `${job.duration_sec.toFixed(1)}s` : '-'}</span>
                    <span>建立：{job.created_at}</span>
                    {job.finished_at && <span>完成：{job.finished_at}</span>}
                  </div>

                  {(job.result_summary || job.cover_action) && (
                    <div className="mt-1.5 text-[11px] text-ink dark:text-ink">
                      {job.result_summary}
                      {job.result_summary && job.cover_action ? '｜' : ''}
                      {job.cover_action}
                    </div>
                  )}

                  {job.error_message && (
                    <div className="mt-1.5 rounded-theme-input bg-danger-soft px-2.5 py-1.5 text-[11px] text-danger dark:bg-danger-soft dark:text-danger">
                      {job.error_message}
                    </div>
                  )}

                  {expanded && (
                    <div className="mt-3 space-y-2 border-t border-hairline pt-2.5 text-[11px] dark:border-hairline">
                      <div className="font-semibold text-ink-muted dark:text-ink-muted">
                        來源路徑：{job.source_paths.join('、') || '-'}
                        {job.cleanup_source ? '（成功後清理來源）' : '（保留來源）'}
                      </div>
                      {job.files_detail.length > 0 ? (
                        <div className="space-y-1">
                          {job.files_detail.map((fd, idx) => (
                            <div
                              key={`${fd.source_rel}-${idx}`}
                              className="flex flex-wrap items-center justify-between gap-2 rounded-theme-input bg-surface px-2.5 py-1.5 font-mono dark:bg-surface"
                            >
                              <div className="min-w-0 flex-1 break-all">
                                <span className="font-semibold text-ink dark:text-ink">
                                  [{FILE_ACTION_LABELS[fd.action] || fd.action}]
                                </span>{' '}
                                <span className="text-ink-muted dark:text-ink-muted">{fd.source_rel}</span>
                                {fd.dest_rel && (
                                  <span className="text-stock dark:text-stock">
                                    {' '}→ {fd.dest_root_code}/{fd.dest_rel}
                                  </span>
                                )}
                              </div>
                              <span className="shrink-0 tabular-nums text-ink-muted dark:text-ink-muted">
                                {formatBytes(fd.size_bytes)}
                                {fd.sha256 ? ` · SHA256:${fd.sha256.slice(0, 8)}` : ''}
                              </span>
                            </div>
                          ))}
                        </div>
                      ) : (
                        <div className="text-ink-muted dark:text-ink-muted">尚無逐檔明細。</div>
                      )}
                    </div>
                  )}
                </div>
              );
            })
          ) : (
            <div className="rounded-theme-input border border-dashed border-hairline bg-subtle/25 p-8 text-center text-xs text-ink-muted dark:border-hairline dark:bg-subtle/25 dark:text-ink-muted">
              目前沒有符合條件的搬移任務紀錄。
            </div>
          )}
        </div>

        {data && data.total > 0 && (
          <div className="mt-4">
            <PaginationBar
              page={data.page}
              totalPages={data.total_pages}
              total={data.total}
              elapsedMs={0}
              onChangePage={(p) => setPage(p)}
            />
          </div>
        )}
      </section>
    </div>
  );
};

export default TransferJobsPanel;
