import React, { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { ArrowRight, Copy, FolderSearch, Search } from 'lucide-react';
import { lookupLocations } from '../api/client';
import {
  EMPTY_MESSAGES,
  LOCATION_STATE_LABELS,
  SEARCH_PLACEHOLDERS,
  formatBytes,
} from '../data/mockData';
import type { LocationLookupResponse, PathMode } from '../types/eva';

export interface LocationLookupPageProps {
  readonly pathMode: PathMode;
  readonly onOpenVideo: (videoId: number) => void;
  readonly onCopyText: (text: string, label: string) => void;
}

export const LocationLookupPage: React.FC<LocationLookupPageProps> = ({
  pathMode,
  onOpenVideo,
  onCopyText,
}) => {
  const [searchParams, setSearchParams] = useSearchParams();
  const [input, setInput] = useState(() => searchParams.get('q') || '');
  const [data, setData] = useState<LocationLookupResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runLookup = useCallback(async (queryText: string) => {
    const trimmed = queryText.trim();
    if (!trimmed) return;
    setLoading(true);
    setError(null);
    try {
      const res = await lookupLocations(trimmed, 60);
      setData(res);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : '路徑反查失敗');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const urlQ = searchParams.get('q');
    if (urlQ) {
      setInput(urlQ);
      runLookup(urlQ);
    }
  }, [searchParams, runLookup]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim()) return;
    const next = new URLSearchParams(searchParams);
    next.set('q', input.trim());
    setSearchParams(next, { replace: true });
    runLookup(input);
  };

  return (
    <div className="space-y-5">
      <section className="rounded-theme-card border border-hairline bg-surface p-5 shadow-theme-card dark:border-hairline dark:bg-surface">
        <div className="flex items-center gap-2">
          <FolderSearch className="h-5 w-5 text-accent dark:text-accent" />
          <h1 className="font-display text-lg font-bold text-ink dark:text-ink sm:text-xl">
            舊路徑反查（Append-Only 全歷程追蹤）
          </h1>
        </div>
        <p className="mt-1 text-xs leading-relaxed text-ink-muted dark:text-ink-muted">
          支援貼上歷史搬移前的 Linux / Windows SMB 路徑（如 PSE_CACHEDEV3、CSD_CACHEDEV3 或舊檔名），即時對照目前位於 NAS 現役儲存池的新位置與對應番號。
        </p>

        <form onSubmit={handleSubmit} className="mt-4 flex flex-col gap-2 sm:flex-row">
          <div className="relative flex flex-1 items-center gap-2 rounded-theme-input border border-hairline bg-subtle px-3.5 py-2.5 shadow-theme-input focus-within:border-accent dark:border-hairline dark:bg-subtle">
            <Search className="h-4 w-4 shrink-0 text-ink-muted dark:text-ink-muted" />
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder={SEARCH_PLACEHOLDERS.lookup}
              className="w-full bg-transparent font-mono text-xs text-ink placeholder:text-ink-muted/75 focus:outline-none dark:text-ink sm:text-sm"
            />
          </div>
          <button
            type="submit"
            disabled={loading || !input.trim()}
            className="tactile-press rounded-theme-pill bg-accent px-5 py-2.5 text-xs font-semibold text-white shadow-theme-btn disabled:opacity-50 dark:bg-accent dark:text-canvas sm:text-sm"
          >
            {loading ? '反查中…' : '立即反查'}
          </button>
        </form>
      </section>

      {error && (
        <div className="rounded-theme-card border border-danger/40 bg-danger-soft px-4 py-3 text-xs text-danger dark:border-danger/40 dark:bg-danger-soft dark:text-danger">
          {error}
        </div>
      )}

      {!data && !loading && (
        <div className="rounded-theme-card border border-dashed border-hairline bg-surface p-10 text-center text-sm text-ink-muted dark:border-hairline dark:bg-surface dark:text-ink-muted">
          {EMPTY_MESSAGES.lookupIdle}
        </div>
      )}

      {data && (
        <section className="space-y-3">
          <div className="flex items-center justify-between px-1 font-mono text-xs text-ink-muted dark:text-ink-muted">
            <span>
              關鍵字「{data.query}」共命中 {data.items.length} 筆實體位置紀錄
            </span>
            <span>耗時 {data.elapsed_ms.toFixed(1)} ms</span>
          </div>

          {data.items.length === 0 ? (
            <div className="rounded-theme-card border border-dashed border-hairline bg-surface p-10 text-center text-sm text-ink-muted dark:border-hairline dark:bg-surface dark:text-ink-muted">
              {EMPTY_MESSAGES.lookupEmpty}
            </div>
          ) : (
            <div className="space-y-3">
              {data.items.map((hit) => {
                const matchedPath =
                  hit.paths[pathMode] || hit.paths.linux || hit.relative_path;
                const codeLabel = hit.canonical_code || `#${hit.video_id}`;
                return (
                  <article
                    key={hit.location_id}
                    className="rounded-theme-card border border-hairline bg-surface p-4 shadow-theme-card dark:border-hairline dark:bg-surface"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <button
                          type="button"
                          onClick={() => onOpenVideo(hit.video_id)}
                          className="tactile-press rounded-theme-pill border border-accent/40 bg-accent-soft px-2.5 py-0.5 font-mono text-xs font-semibold text-accent hover:bg-accent hover:text-white dark:border-accent/40 dark:bg-accent-soft dark:text-accent dark:hover:text-canvas"
                        >
                          {codeLabel}
                        </button>
                        <span
                          className={`rounded-theme-pill px-2 py-0.5 text-[11px] font-medium ${
                            hit.location_state === 'active'
                              ? 'bg-stock-soft text-stock dark:bg-stock-soft dark:text-stock'
                              : 'bg-subtle text-ink-muted dark:bg-subtle dark:text-ink-muted'
                          }`}
                        >
                          {LOCATION_STATE_LABELS[hit.location_state] || hit.location_state}
                        </span>
                        <span className="font-mono text-[11px] text-ink-muted dark:text-ink-muted">
                          {hit.root_code} · {hit.location_type}
                        </span>
                      </div>

                      <button
                        type="button"
                        onClick={() => onCopyText(matchedPath, '已複製命中路徑')}
                        className="tactile-press inline-flex items-center gap-1 rounded-theme-pill border border-hairline bg-subtle px-2.5 py-1 text-[11px] font-medium text-ink dark:border-hairline dark:bg-subtle dark:text-ink"
                      >
                        <Copy className="h-3 w-3" />
                        <span>複製路徑</span>
                      </button>
                    </div>

                    <button
                      type="button"
                      onClick={() => onOpenVideo(hit.video_id)}
                      className="mt-2 block text-left font-display text-sm font-semibold text-ink hover:text-accent dark:text-ink"
                    >
                      {hit.title || `（無標題 · ${codeLabel}）`}
                    </button>

                    <div className="mt-1.5 break-all rounded-theme-input bg-subtle/70 px-3 py-2 font-mono text-xs text-ink-muted dark:bg-subtle/70 dark:text-ink-muted">
                      {matchedPath}
                    </div>

                    {hit.current_nas_videos.length > 0 && (
                      <div className="mt-3 space-y-1.5 border-t border-hairline/70 pt-2.5 dark:border-hairline/70">
                        <div className="text-[11px] font-semibold text-stock dark:text-stock">
                          目前 NAS 現役影片落腳處（{hit.current_nas_videos.length}）
                        </div>
                        {hit.current_nas_videos.map((cv) => {
                          const curPath =
                            cv.paths[pathMode] || cv.paths.linux || cv.relative_path;
                          return (
                            <div
                              key={cv.file_id}
                              className="flex flex-wrap items-center justify-between gap-2 rounded-theme-input bg-stock-soft/45 px-3 py-1.5 text-xs dark:bg-stock-soft/35"
                            >
                              <div className="flex min-w-0 flex-1 items-center gap-1.5 break-all font-mono text-[11px] text-ink dark:text-ink">
                                <ArrowRight className="h-3.5 w-3.5 shrink-0 text-stock dark:text-stock" />
                                <span>
                                  [{cv.root_code}] {curPath} ({formatBytes(cv.size_bytes)})
                                </span>
                              </div>
                              <button
                                type="button"
                                onClick={() => onCopyText(curPath, '已複製現役路徑')}
                                className="rounded-theme-pill px-2 py-0.5 text-[11px] font-medium text-stock hover:underline dark:text-stock"
                              >
                                複製
                              </button>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </section>
      )}
    </div>
  );
};

export default LocationLookupPage;
