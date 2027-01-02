import React, { useCallback, useEffect, useState } from 'react';
import {
  ExternalLink,
  Image as ImageIcon,
  Loader2,
  Search,
  Sparkles,
  Star,
  X,
} from 'lucide-react';
import { buildPilotCoverProxyUrl, lookupPilotMetadata } from '../api/client';
import { formatSeriesBilingual } from '../data/mockData';
import type { PilotMetadataCandidate } from '../types/eva';

export interface MetadataLookupModalProps {
  readonly open: boolean;
  readonly initialCode: string;
  readonly onClose: () => void;
  readonly onApply: (candidate: PilotMetadataCandidate) => void;
}

export const MetadataLookupModal: React.FC<MetadataLookupModalProps> = ({
  open,
  initialCode,
  onClose,
  onApply,
}) => {
  const [queryCode, setQueryCode] = useState(initialCode);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [candidates, setCandidates] = useState<readonly PilotMetadataCandidate[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [elapsedMs, setElapsedMs] = useState<number | null>(null);
  const [failedImages, setFailedImages] = useState<Record<string, boolean>>({});

  const runLookup = useCallback(async (codeToSearch: string) => {
    const clean = codeToSearch.trim();
    if (!clean) {
      setError('請輸入要查詢補齊的番號');
      return;
    }
    setLoading(true);
    setError(null);
    setFailedImages({});
    try {
      const res = await lookupPilotMetadata(clean);
      setCandidates(res.candidates);
      setElapsedMs(res.elapsed_ms);
      setSelectedId(res.candidates[0]?.candidate_id ?? null);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : '查詢 Metadata 失敗');
      setCandidates([]);
      setSelectedId(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!open) return;
    setQueryCode(initialCode);
    setCandidates([]);
    setSelectedId(null);
    setError(null);
    setElapsedMs(null);
    if (initialCode.trim()) {
      void runLookup(initialCode);
    }
  }, [open, initialCode, runLookup]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open) return null;

  const selected = candidates.find((c) => c.candidate_id === selectedId) || null;

  const handleSubmitQuery = (e: React.FormEvent) => {
    e.preventDefault();
    void runLookup(queryCode);
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="資料補齊候選確認"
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
            <Sparkles className="h-5 w-5 text-accent dark:text-accent" />
            <div>
              <h2 className="font-display text-base font-bold text-ink dark:text-ink">
                資料補齊（JAV-Pilot 單選確認）
              </h2>
              <p className="text-[11px] text-ink-muted dark:text-ink-muted">
                請選擇 1 筆資料帶入編輯表單；空白欄位將保留表單原值。若作品原本缺少本機封面且候選有圖，帶入時將立即補齊本機封面。
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="關閉資料補齊視窗"
            className="tactile-press flex h-8 w-8 items-center justify-center rounded-theme-pill border border-hairline bg-subtle text-ink-muted hover:text-ink dark:border-hairline dark:bg-subtle dark:text-ink-muted"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* 查詢列 */}
        <div className="border-b border-hairline/70 px-5 py-3 dark:border-hairline/70">
          <form onSubmit={handleSubmitQuery} className="flex items-center gap-2">
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-muted dark:text-ink-muted" />
              <input
                type="text"
                value={queryCode}
                onChange={(e) => setQueryCode(e.target.value)}
                placeholder="輸入番號重新查詢…"
                className="w-full rounded-theme-pill border border-hairline bg-subtle/50 py-1.5 pl-9 pr-3 font-mono text-xs text-ink focus:border-accent focus:outline-none dark:border-hairline dark:bg-subtle/50 dark:text-ink"
              />
            </div>
            <button
              type="submit"
              disabled={loading}
              className="tactile-press inline-flex items-center gap-1 rounded-theme-pill bg-accent px-4 py-1.5 text-xs font-semibold text-white shadow-theme-btn disabled:opacity-60 dark:bg-accent dark:text-canvas"
            >
              {loading && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              <span>重新查詢</span>
            </button>
          </form>
        </div>

        {/* 候選單選清單 */}
        <div className="flex-1 space-y-3 overflow-y-auto p-5 text-xs">
          {loading && (
            <div className="flex items-center justify-center gap-2 py-12 text-ink-muted dark:text-ink-muted">
              <Loader2 className="h-4 w-4 animate-spin" />
              <span>正在向 JAV-Pilot 查詢 {queryCode} 的各來源 Metadata…</span>
            </div>
          )}

          {error && (
            <div className="rounded-theme-input border border-danger/40 bg-danger-soft px-3.5 py-2.5 text-danger dark:border-danger/40 dark:bg-danger-soft dark:text-danger">
              {error}
            </div>
          )}

          {!loading && !error && candidates.length === 0 && (
            <div className="rounded-theme-input border border-dashed border-hairline bg-subtle/30 p-8 text-center text-ink-muted dark:border-hairline dark:bg-subtle/30 dark:text-ink-muted">
              查無符合 <span className="font-mono font-semibold text-ink dark:text-ink">{queryCode}</span> 的 Metadata，可嘗試調整番號後重新查詢。
            </div>
          )}

          {!loading && candidates.length > 0 && (
            <>
              <div className="flex items-center justify-between text-[11px] text-ink-muted dark:text-ink-muted">
                <span>共 {candidates.length} 筆候選結果（單選）</span>
                {elapsedMs !== null && (
                  <span className="font-mono">{(elapsedMs / 1000).toFixed(1)}s</span>
                )}
              </div>

              {candidates.map((cand) => {
                const checked = cand.candidate_id === selectedId;
                const imgFailed = Boolean(failedImages[cand.candidate_id]);
                return (
                  <label
                    key={cand.candidate_id}
                    className={`flex cursor-pointer gap-3 rounded-theme-input border p-3 transition-colors ${
                      checked
                        ? 'border-accent bg-accent-soft/30 ring-1 ring-accent/30 dark:border-accent dark:bg-accent-soft/30'
                        : 'border-hairline bg-subtle/35 hover:border-accent/40 dark:border-hairline dark:bg-subtle/35'
                    }`}
                  >
                    <input
                      type="radio"
                      name="metadata-candidate"
                      checked={checked}
                      onChange={() => setSelectedId(cand.candidate_id)}
                      className="mt-1 h-4 w-4 shrink-0 accent-accent"
                    />

                    <div className="relative aspect-[3/2] w-24 shrink-0 overflow-hidden rounded-theme-media border border-hairline bg-subtle sm:w-28 dark:border-hairline dark:bg-subtle">
                      {cand.cover_url && !imgFailed ? (
                        <img
                          src={buildPilotCoverProxyUrl(cand.cover_url)}
                          alt={cand.canonical_code}
                          loading="lazy"
                          onError={() =>
                            setFailedImages((prev) => ({
                              ...prev,
                              [cand.candidate_id]: true,
                            }))
                          }
                          className="h-full w-full object-cover object-top"
                        />
                      ) : (
                        <div className="flex h-full w-full items-center justify-center text-ink-muted dark:text-ink-muted">
                          <ImageIcon className="h-4 w-4 opacity-50" />
                        </div>
                      )}
                    </div>

                    <div className="min-w-0 flex-1 space-y-1.5">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span
                          className={`rounded-theme-pill px-2 py-0.5 text-[10px] font-semibold ${
                            cand.source_key === 'merged'
                              ? 'bg-stock-soft text-stock dark:bg-stock-soft dark:text-stock'
                              : 'bg-surface text-ink dark:bg-surface dark:text-ink'
                          }`}
                        >
                          {cand.source_label}
                        </span>
                        <span className="font-mono font-bold text-accent dark:text-accent">
                          {cand.canonical_code}
                        </span>
                        {cand.rating !== null && (
                          <span className="inline-flex items-center gap-0.5 font-mono text-[10px] text-gold dark:text-gold">
                            <Star className="h-2.5 w-2.5 fill-current" />
                            {cand.rating.toFixed(2)}
                            {cand.votes ? ` (${cand.votes})` : ''}
                          </span>
                        )}
                        {cand.source_url && (
                          <a
                            href={cand.source_url}
                            target="_blank"
                            rel="noreferrer"
                            onClick={(e) => e.stopPropagation()}
                            aria-label="開啟來源頁面"
                            className="text-ink-muted hover:text-accent dark:text-ink-muted"
                          >
                            <ExternalLink className="h-3 w-3" />
                          </a>
                        )}
                      </div>

                      <div className="grid grid-cols-1 gap-1 text-[11px] sm:grid-cols-2">
                        <div className="sm:col-span-2">
                          <span className="text-ink-muted dark:text-ink-muted">標題：</span>
                          <span className="font-medium text-ink dark:text-ink">
                            {cand.title || '（空）'}
                          </span>
                        </div>
                        <div>
                          <span className="text-ink-muted dark:text-ink-muted">發行：</span>
                          <span className="font-mono text-ink dark:text-ink">
                            {cand.release_date || '（空）'}
                          </span>
                        </div>
                        <div>
                          <span className="text-ink-muted dark:text-ink-muted">片商：</span>
                          <span className="text-ink dark:text-ink">{cand.maker || '（空）'}</span>
                        </div>
                        <div>
                          <span className="text-ink-muted dark:text-ink-muted">導演：</span>
                          <span className="text-ink dark:text-ink">{cand.director || '（空）'}</span>
                        </div>
                        <div>
                          <span className="text-ink-muted dark:text-ink-muted">系列：</span>
                          <span className="text-ink dark:text-ink">
                            {cand.series ? formatSeriesBilingual(cand.series, cand.series_zh) : '（空）'}
                          </span>
                        </div>
                        <div className="sm:col-span-2">
                          <span className="text-ink-muted dark:text-ink-muted">演員：</span>
                          <span className="text-ink dark:text-ink">
                            {cand.actors.length > 0 ? cand.actors.join('、') : '（空）'}
                          </span>
                        </div>
                      </div>
                    </div>
                  </label>
                );
              })}
            </>
          )}
        </div>

        {/* 底部操作列 */}
        <div className="flex items-center justify-between gap-2 border-t border-hairline bg-subtle/30 px-5 py-3.5 dark:border-hairline dark:bg-subtle/30">
          <span className="text-[11px] text-ink-muted dark:text-ink-muted">
            {selected ? `已選取：${selected.source_label}（${selected.canonical_code}）` : '尚未選取候選資料'}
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
              disabled={!selected}
              onClick={() => {
                if (!selected) return;
                onApply(selected);
                onClose();
              }}
              className="tactile-press inline-flex items-center gap-1 rounded-theme-pill bg-accent px-4 py-1.5 text-xs font-semibold text-white shadow-theme-btn disabled:cursor-not-allowed disabled:opacity-50 dark:bg-accent dark:text-canvas"
            >
              <Sparkles className="h-3.5 w-3.5" />
              <span>帶入表單</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};

export default MetadataLookupModal;
