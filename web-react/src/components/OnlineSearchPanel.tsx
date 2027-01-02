import React, { useEffect, useMemo, useState } from 'react';
import {
  CheckCircle2,
  Database,
  ExternalLink,
  Globe,
  Image as ImageIcon,
  Loader2,
  Lock,
  Magnet,
  Search,
  Star,
  XCircle,
} from 'lucide-react';
import {
  buildPilotCoverProxyUrl,
  fetchPilotImportStatus,
  searchPilotOnline,
  startPilotImport,
} from '../api/client';
import type {
  PilotDbStatus,
  PilotImportItemResult,
  PilotImportTaskResponse,
  PilotSearchItem,
  PilotSearchMode,
} from '../types/eva';

export interface OnlineSearchPanelProps {
  readonly onOpenVideo: (videoId: number) => void;
  readonly onImportCompleted?: () => void;
  readonly onNotify?: (message: string, tone?: 'info' | 'success' | 'error') => void;
}

const DB_STATUS_META: Record<PilotDbStatus, { readonly label: string; readonly cls: string }> = {
  new: {
    label: '未收錄',
    cls: 'bg-accent-soft text-accent dark:bg-accent-soft dark:text-accent',
  },
  in_db: {
    label: 'DB 已有',
    cls: 'bg-gold-soft text-gold dark:bg-gold-soft dark:text-gold',
  },
  in_stock: {
    label: 'NAS 已在庫',
    cls: 'bg-stock-soft text-stock dark:bg-stock-soft dark:text-stock',
  },
};

export const OnlineSearchPanel: React.FC<OnlineSearchPanelProps> = ({
  onOpenVideo,
  onImportCompleted,
  onNotify,
}) => {
  const [mode, setMode] = useState<PilotSearchMode>('code');
  const [queryText, setQueryText] = useState('');
  const [actorLimit, setActorLimit] = useState(30);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [warnings, setWarnings] = useState<readonly string[]>([]);
  const [elapsedMs, setElapsedMs] = useState<number | null>(null);
  const [items, setItems] = useState<readonly PilotSearchItem[]>([]);
  const [selectedCodes, setSelectedCodes] = useState<string[]>([]);
  const [downloadCover, setDownloadCover] = useState(true);
  const [failedImages, setFailedImages] = useState<Record<string, boolean>>({});

  const [submitting, setSubmitting] = useState(false);
  const [importTask, setImportTask] = useState<PilotImportTaskResponse | null>(null);

  const importResultByCode = useMemo(() => {
    const map: Record<string, PilotImportItemResult> = {};
    for (const r of importTask?.results || []) {
      map[r.canonical_code] = r;
    }
    return map;
  }, [importTask]);

  useEffect(() => {
    if (!importTask || importTask.status !== 'running') return;
    const timer = window.setInterval(() => {
      fetchPilotImportStatus(importTask.task_id)
        .then((next) => {
          setImportTask(next);
          if (next.status !== 'running') {
            window.clearInterval(timer);
            if (next.status === 'completed') {
              onNotify?.(
                `寫入完成：新增 ${next.created_count}、更新 ${next.updated_count}、封面 ${next.covers_downloaded}、失敗 ${next.failed_count}`,
                next.failed_count > 0 ? 'info' : 'success'
              );
              // 更新清單內剛寫入的 DB 狀態與 video_id
              setItems((prev) =>
                prev.map((it) => {
                  const res = next.results.find((r) => r.canonical_code === it.canonical_code);
                  if (!res || res.action === 'failed' || !res.video_id) return it;
                  return {
                    ...it,
                    existing_video_id: res.video_id,
                    db_status: it.db_status === 'in_stock' ? 'in_stock' : 'in_db',
                    existing_magnet_count: Math.max(
                      it.existing_magnet_count,
                      res.magnets_count ?? 0
                    ),
                    existing_has_cover: it.existing_has_cover || Boolean(res.cover_downloaded),
                  };
                })
              );
              onImportCompleted?.();
            } else {
              onNotify?.(next.error || '線上匯入任務失敗', 'error');
            }
          }
        })
        .catch(() => {});
    }, 1200);
    return () => window.clearInterval(timer);
  }, [importTask, onImportCompleted, onNotify]);

  const isRankingMode = mode === 'topnew' || mode === 'tophot';

  const runSearch = async (targetMode: PilotSearchMode, rawQuery = queryText) => {
    const isRank = targetMode === 'topnew' || targetMode === 'tophot';
    const q = rawQuery.trim();
    if (!isRank && !q) {
      setSearchError(targetMode === 'code' ? '請輸入至少一個番號' : '請輸入要查詢的演員名稱');
      return;
    }
    setSearching(true);
    setSearchError(null);
    setWarnings([]);
    setFailedImages({});
    setImportTask(null);
    try {
      const res = await searchPilotOnline({
        mode: targetMode,
        query: isRank ? '' : q,
        limit: isRank ? 10 : targetMode === 'actor' ? actorLimit : undefined,
      });
      setItems(res.items);
      setWarnings(res.errors);
      setElapsedMs(res.elapsed_ms);
      // 預設僅勾選未收錄的新作品
      const autoNew = res.items
        .filter((it) => it.db_status === 'new')
        .map((it) => it.canonical_code);
      setSelectedCodes(autoNew);
    } catch (err: unknown) {
      setSearchError(err instanceof Error ? err.message : '線上查詢失敗');
      setItems([]);
      setSelectedCodes([]);
    } finally {
      setSearching(false);
    }
  };

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    await runSearch(mode);
  };

  const handleSelectMode = (nextMode: PilotSearchMode) => {
    setMode(nextMode);
    setSearchError(null);
    if (nextMode === 'topnew' || nextMode === 'tophot') {
      void runSearch(nextMode, '');
    }
  };

  const toggleCode = (code: string) => {
    setSelectedCodes((prev) =>
      prev.includes(code) ? prev.filter((c) => c !== code) : [...prev, code]
    );
  };

  const selectNewOnly = () => {
    setSelectedCodes(items.filter((it) => it.db_status === 'new').map((it) => it.canonical_code));
  };

  const selectAll = () => {
    setSelectedCodes(items.map((it) => it.canonical_code));
  };

  const clearSelection = () => {
    setSelectedCodes([]);
  };

  const handleImport = async () => {
    const selectedItems = items.filter((it) => selectedCodes.includes(it.canonical_code));
    if (selectedItems.length === 0 || submitting || importTask?.status === 'running') return;
    setSubmitting(true);
    setSearchError(null);
    try {
      const task = await startPilotImport({
        items: selectedItems,
        download_cover: downloadCover,
      });
      setImportTask(task);
    } catch (err: unknown) {
      setSearchError(err instanceof Error ? err.message : '啟動寫入任務失敗');
    } finally {
      setSubmitting(false);
    }
  };

  const newCount = items.filter((it) => it.db_status === 'new').length;
  const progressPct =
    importTask && importTask.total_items > 0
      ? Math.round((importTask.completed_items * 100) / importTask.total_items)
      : 0;
  const isImporting = importTask?.status === 'running';

  return (
    <div className="space-y-5">
      {/* 查詢控制列 */}
      <section className="rounded-theme-card border border-hairline bg-surface p-5 shadow-theme-card dark:border-hairline dark:bg-surface">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="inline-flex items-center gap-2 font-display text-base font-bold text-ink dark:text-ink">
              <Globe className="h-4 w-4 text-accent dark:text-accent" />
              <span>JAV-Pilot 線上查詢與匯入</span>
            </h2>
            <p className="mt-0.5 text-xs text-ink-muted dark:text-ink-muted">
              番號模式即時回傳完整 Metadata 與磁力（FC2 自動切源）；演員與 Top 榜單先列清單供勾選，寫入資料庫時才補抓磁力。
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-1.5 rounded-theme-card border border-hairline bg-subtle/60 p-1 text-xs sm:rounded-theme-pill dark:border-hairline dark:bg-subtle/60">
            {(
              [
                ['code', '番號查詢'],
                ['actor', '演員查詢'],
                ['topnew', 'Top New 10'],
                ['tophot', 'Top Hot 10'],
              ] as const
            ).map(([id, label]) => (
              <button
                key={id}
                type="button"
                onClick={() => handleSelectMode(id)}
                className={`tactile-press whitespace-nowrap rounded-theme-pill px-3 py-1 font-semibold transition-colors ${
                  mode === id
                    ? 'bg-accent text-white dark:bg-accent dark:text-canvas'
                    : 'text-ink-muted hover:text-ink dark:text-ink-muted'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <form onSubmit={handleSearch} className="mt-4 flex flex-wrap items-center gap-2">
          {isRankingMode ? (
            <div className="flex min-w-[220px] flex-1 items-center rounded-theme-pill border border-hairline bg-subtle/40 px-4 py-2 text-xs text-ink-muted dark:border-hairline dark:bg-subtle/40 dark:text-ink-muted">
              {mode === 'topnew'
                ? '目前榜單：JAVDB 有碼日榜 ＋ FANZA AV 日榜（各取前 10 筆並自動去重）'
                : '目前榜單：JAVDB 有碼週榜 ＋ FANZA AV 實時榜（各取前 10 筆並自動去重）'}
            </div>
          ) : (
            <div className="relative min-w-[220px] flex-1">
              <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-muted dark:text-ink-muted" />
              <input
                type="text"
                value={queryText}
                onChange={(e) => setQueryText(e.target.value)}
                placeholder={
                  mode === 'code'
                    ? '輸入番號（多筆請用空白或逗號分隔，例：SNOS-535, FC2-PPV-4692253）'
                    : '輸入演員名稱（例：河北彩花、三上悠亞）'
                }
                className="w-full rounded-theme-pill border border-hairline bg-subtle/50 py-2 pl-10 pr-4 text-xs text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none dark:border-hairline dark:bg-subtle/50 dark:text-ink"
              />
            </div>
          )}

          {mode === 'actor' && (
            <select
              value={actorLimit}
              onChange={(e) => setActorLimit(Number(e.target.value))}
              aria-label="查詢數量上限"
              className="rounded-theme-pill border border-hairline bg-subtle/50 px-3 py-2 text-xs text-ink focus:border-accent focus:outline-none dark:border-hairline dark:bg-subtle/50 dark:text-ink"
            >
              {[20, 30, 50, 100].map((n) => (
                <option key={n} value={n}>
                  上限 {n} 筆
                </option>
              ))}
            </select>
          )}

          <button
            type="submit"
            disabled={searching}
            className="tactile-press inline-flex items-center gap-1.5 rounded-theme-pill bg-accent px-5 py-2 text-xs font-semibold text-white shadow-theme-btn disabled:opacity-60 dark:bg-accent dark:text-canvas"
          >
            {searching ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Search className="h-3.5 w-3.5" />}
            <span>{searching ? '查詢中…' : isRankingMode ? '重新拉取' : '立即查詢'}</span>
          </button>
        </form>

        {searchError && (
          <div className="mt-3 rounded-theme-input border border-danger/40 bg-danger-soft px-3.5 py-2 text-xs text-danger dark:border-danger/40 dark:bg-danger-soft dark:text-danger">
            {searchError}
          </div>
        )}

        {warnings.length > 0 && (
          <div className="mt-3 space-y-1 rounded-theme-input border border-gold/40 bg-gold-soft px-3.5 py-2 text-[11px] text-ink dark:border-gold/40 dark:bg-gold-soft dark:text-ink">
            {warnings.map((w, i) => (
              <div key={`${w}-${i}`}>{w}</div>
            ))}
          </div>
        )}
      </section>

      {/* 背景匯入進度條 */}
      {importTask && (
        <section className="rounded-theme-card border border-accent/40 bg-surface p-4 shadow-theme-card dark:border-accent/40 dark:bg-surface">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex items-center gap-2 font-semibold text-ink dark:text-ink">
              {importTask.status === 'running' ? (
                <Loader2 className="h-4 w-4 animate-spin text-accent dark:text-accent" />
              ) : importTask.status === 'completed' ? (
                <CheckCircle2 className="h-4 w-4 text-stock dark:text-stock" />
              ) : (
                <XCircle className="h-4 w-4 text-danger dark:text-danger" />
              )}
              <span>
                {importTask.status === 'running'
                  ? `寫入資料庫中… ${importTask.current_code || ''}`
                  : importTask.status === 'completed'
                    ? '寫入資料庫完成'
                    : '寫入資料庫失敗'}
              </span>
            </div>
            <span className="font-mono text-[11px] font-semibold tabular-nums text-ink-muted dark:text-ink-muted">
              {importTask.completed_items}/{importTask.total_items}（{progressPct}%）
            </span>
          </div>

          <div className="mt-2.5 h-2 w-full overflow-hidden rounded-theme-pill bg-hairline/70 dark:bg-hairline/70">
            <div
              className={`h-full rounded-theme-pill transition-all duration-300 ${
                importTask.status === 'completed'
                  ? 'bg-stock dark:bg-stock'
                  : importTask.status === 'failed'
                    ? 'bg-danger dark:bg-danger'
                    : 'bg-accent dark:bg-accent'
              }`}
              style={{ width: `${Math.min(100, Math.max(0, progressPct))}%` }}
            />
          </div>

          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 font-mono text-[11px] tabular-nums text-ink-muted dark:text-ink-muted">
            <span>新增：{importTask.created_count}</span>
            <span>更新：{importTask.updated_count}</span>
            <span>磁力：{importTask.magnets_total}</span>
            <span>封面下載：{importTask.covers_downloaded}</span>
            <span>失敗：{importTask.failed_count}</span>
          </div>
        </section>
      )}

      {/* 結果列表與批次寫入工具列 */}
      {items.length > 0 && (
        <section className="rounded-theme-card border border-hairline bg-surface p-5 shadow-theme-card dark:border-hairline dark:bg-surface">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-hairline pb-3.5 dark:border-hairline">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="font-semibold text-ink dark:text-ink">
                查到 {items.length} 筆（未收錄 {newCount} 筆）
              </span>
              {elapsedMs !== null && (
                <span className="font-mono text-[11px] text-ink-muted dark:text-ink-muted">
                  · {(elapsedMs / 1000).toFixed(1)}s
                </span>
              )}
              <button
                type="button"
                onClick={selectNewOnly}
                className="tactile-press rounded-theme-pill border border-hairline bg-subtle px-2.5 py-1 text-[11px] font-medium text-ink hover:border-accent/50 dark:border-hairline dark:bg-subtle dark:text-ink"
              >
                僅選未收錄
              </button>
              <button
                type="button"
                onClick={selectAll}
                className="tactile-press rounded-theme-pill border border-hairline bg-subtle px-2.5 py-1 text-[11px] font-medium text-ink hover:border-accent/50 dark:border-hairline dark:bg-subtle dark:text-ink"
              >
                全選
              </button>
              <button
                type="button"
                onClick={clearSelection}
                className="tactile-press rounded-theme-pill border border-hairline bg-subtle px-2.5 py-1 text-[11px] font-medium text-ink-muted hover:text-ink dark:border-hairline dark:bg-subtle dark:text-ink-muted"
              >
                取消全選
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <label className="flex cursor-pointer items-center gap-1.5 text-xs text-ink dark:text-ink">
                <input
                  type="checkbox"
                  checked={downloadCover}
                  onChange={(e) => setDownloadCover(e.target.checked)}
                  className="h-4 w-4 accent-accent"
                />
                <span>同步下載封面至 EVA_COVERS 並建縮圖</span>
              </label>

              <button
                type="button"
                disabled={selectedCodes.length === 0 || submitting || isImporting}
                onClick={handleImport}
                className="tactile-press inline-flex items-center gap-1.5 rounded-theme-pill bg-stock px-4 py-1.5 text-xs font-semibold text-white shadow-theme-btn disabled:cursor-not-allowed disabled:opacity-50 dark:bg-stock dark:text-canvas"
              >
                {submitting || isImporting ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Database className="h-3.5 w-3.5" />
                )}
                <span>寫入資料庫（{selectedCodes.length} 筆）</span>
              </button>
            </div>
          </div>

          <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
            {items.map((it) => {
              const checked = selectedCodes.includes(it.canonical_code);
              const badge = DB_STATUS_META[it.db_status];
              const impRes = importResultByCode[it.canonical_code];
              const imgFailed = Boolean(failedImages[it.canonical_code]);

              return (
                <div
                  key={it.canonical_code}
                  className={`flex gap-3 rounded-theme-input border p-3 text-xs transition-colors ${
                    checked
                      ? 'border-accent/60 bg-accent-soft/25 dark:border-accent/60 dark:bg-accent-soft/25'
                      : 'border-hairline bg-subtle/35 dark:border-hairline dark:bg-subtle/35'
                  }`}
                >
                  <div className="pt-0.5">
                    <input
                      type="checkbox"
                      checked={checked}
                      disabled={isImporting}
                      onChange={() => toggleCode(it.canonical_code)}
                      aria-label={`勾選 ${it.canonical_code}`}
                      className="h-4 w-4 cursor-pointer accent-accent"
                    />
                  </div>

                  <div className="relative aspect-[3/2] w-28 shrink-0 overflow-hidden rounded-theme-media border border-hairline bg-subtle sm:w-32 dark:border-hairline dark:bg-subtle">
                    {it.cover_url && !imgFailed ? (
                      <img
                        src={buildPilotCoverProxyUrl(it.cover_url)}
                        alt={it.canonical_code}
                        loading="lazy"
                        onError={() =>
                          setFailedImages((prev) => ({ ...prev, [it.canonical_code]: true }))
                        }
                        className="h-full w-full object-cover object-top"
                      />
                    ) : (
                      <div className="flex h-full w-full items-center justify-center text-ink-muted dark:text-ink-muted">
                        <ImageIcon className="h-5 w-5 opacity-50" />
                      </div>
                    )}
                  </div>

                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      {it.existing_video_id !== null ? (
                        <button
                          type="button"
                          onClick={() => onOpenVideo(it.existing_video_id!)}
                          className="font-mono font-bold text-accent hover:underline dark:text-accent"
                        >
                          {it.canonical_code}
                        </button>
                      ) : (
                        <span className="font-mono font-bold text-ink dark:text-ink">
                          {it.canonical_code}
                        </span>
                      )}

                      <span className={`rounded-theme-pill px-2 py-0.5 text-[10px] font-semibold ${badge.cls}`}>
                        {badge.label}
                      </span>

                      {it.existing_is_locked && (
                        <span
                          title="主表 Metadata 已鎖定，匯入時僅更新來源與磁力"
                          className="inline-flex items-center gap-0.5 rounded-theme-pill bg-surface px-1.5 py-0.5 text-[10px] text-stock dark:bg-surface dark:text-stock"
                        >
                          <Lock className="h-2.5 w-2.5" />
                          鎖定
                        </span>
                      )}

                      {it.source_url && (
                        <a
                          href={it.source_url}
                          target="_blank"
                          rel="noreferrer"
                          aria-label={`開啟 ${it.canonical_code} 來源頁面`}
                          className="text-ink-muted hover:text-accent dark:text-ink-muted"
                        >
                          <ExternalLink className="h-3 w-3" />
                        </a>
                      )}
                    </div>

                    <div className="line-clamp-2 font-medium leading-snug text-ink dark:text-ink">
                      {it.title}
                    </div>

                    <div className="flex flex-wrap items-center gap-x-2.5 gap-y-0.5 font-mono text-[10px] text-ink-muted dark:text-ink-muted">
                      <span>{it.release_date || '-'}</span>
                      {it.rating !== null && (
                        <span className="inline-flex items-center gap-0.5 text-gold dark:text-gold">
                          <Star className="h-2.5 w-2.5 fill-current" />
                          {it.rating.toFixed(2)}
                        </span>
                      )}
                      {it.magnets_loaded ? (
                        <span className="inline-flex items-center gap-0.5">
                          <Magnet className="h-2.5 w-2.5" />
                          {it.magnet_count}
                        </span>
                      ) : (
                        <span>寫入時抓取磁力</span>
                      )}
                      {it.has_ltx && <span className="text-accent dark:text-accent">_LTX</span>}
                      {it.has_4k && <span>4K</span>}
                      {it.has_ch_sub && <span>_C</span>}
                    </div>

                    {it.actors.length > 0 && (
                      <div className="truncate text-[10px] text-ink-muted dark:text-ink-muted">
                        {it.actors.slice(0, 4).join('、')}
                      </div>
                    )}

                    {impRes && (
                      <div
                        className={`text-[10px] font-semibold ${
                          impRes.action === 'failed'
                            ? 'text-danger dark:text-danger'
                            : 'text-stock dark:text-stock'
                        }`}
                      >
                        {impRes.action === 'created' &&
                          `已新增至 DB（磁力 ${impRes.magnets_count ?? 0}${impRes.cover_downloaded ? ' · 已存封面' : ''}）`}
                        {impRes.action === 'updated' &&
                          `已更新 DB（磁力 ${impRes.magnets_count ?? 0}${impRes.cover_downloaded ? ' · 已存封面' : ''}）`}
                        {impRes.action === 'failed' && `匯入失敗：${impRes.error}`}
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      )}
    </div>
  );
};

export default OnlineSearchPanel;
