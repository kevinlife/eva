import React, { useCallback, useEffect, useState } from 'react';
import { FolderInput, Sparkles } from 'lucide-react';
import { fetchTriageList, runCollectUncoded } from '../api/client';
import { EMPTY_MESSAGES, TRIAGE_TABS, formatBytes, formatNumber } from '../data/mockData';
import type { SearchResponse, TriageStatus } from '../types/eva';
import CoverImage from '../components/CoverImage';
import PaginationBar from '../components/PaginationBar';

export interface TriagePageProps {
  readonly refreshVersion: number;
  readonly onOpenVideo: (videoId: number) => void;
  readonly onOpenPromote: (videoId: number) => void;
  readonly onNotify: (text: string, tone?: 'info' | 'success' | 'error') => void;
}

export const TriagePage: React.FC<TriagePageProps> = ({
  refreshVersion,
  onOpenVideo,
  onOpenPromote,
  onNotify,
}) => {
  const [status, setStatus] = useState<TriageStatus>('code_only');
  const [page, setPage] = useState(1);
  const [data, setData] = useState<SearchResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [collecting, setCollecting] = useState(false);

  const loadList = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetchTriageList(status, page, 24);
      setData(res);
    } catch (err: unknown) {
      onNotify(err instanceof Error ? err.message : '載入待整理清單失敗', 'error');
    } finally {
      setLoading(false);
    }
  }, [status, page, onNotify]);

  useEffect(() => {
    loadList();
  }, [loadList, refreshVersion]);

  const handleCollectPreview = async () => {
    setCollecting(true);
    try {
      const res = await runCollectUncoded({ dry_run: true, perform_disk_move: false });
      onNotify(
        res.planned_count > 0
          ? `預覽完成：共有 ${res.planned_count} 個待集中無番號影片可歸入 JCD_AVS/!/`
          : '目前所有無番號影片皆已集中於 JCD_AVS/!/，無需搬移',
        'info'
      );
    } catch (err: unknown) {
      onNotify(err instanceof Error ? err.message : '集中預覽失敗', 'error');
    } finally {
      setCollecting(false);
    }
  };

  const activeTabMeta = TRIAGE_TABS.find((t) => t.id === status);

  return (
    <div className="space-y-5">
      <section className="rounded-theme-card border border-hairline bg-surface p-5 shadow-theme-card dark:border-hairline dark:bg-surface">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="inline-flex items-center gap-2 font-display text-lg font-bold text-ink dark:text-ink sm:text-xl">
              <Sparkles className="h-5 w-5 text-accent dark:text-accent" />
              <span>待識別轉正與缺漏補完工作台</span>
            </h1>
            <p className="mt-1 text-xs text-ink-muted dark:text-ink-muted">
              {activeTabMeta?.hint}
            </p>
          </div>
          <button
            type="button"
            disabled={collecting}
            onClick={handleCollectPreview}
            className="tactile-press inline-flex items-center gap-1.5 rounded-theme-pill border border-hairline bg-subtle px-3.5 py-2 text-xs font-medium text-ink shadow-theme-btn hover:border-accent/50 disabled:opacity-50 dark:border-hairline dark:bg-subtle dark:text-ink"
          >
            <FolderInput className="h-3.5 w-3.5 text-accent dark:text-accent" />
            <span>{collecting ? '檢查中…' : '預覽無番號集中 (!/)'}</span>
          </button>
        </div>

        <div className="mt-4 flex flex-wrap gap-2">
          {TRIAGE_TABS.map((tab) => {
            const active = tab.id === status;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => {
                  setStatus(tab.id);
                  setPage(1);
                }}
                className={`tactile-press rounded-theme-pill border px-3.5 py-1.5 text-xs font-medium transition-all ${
                  active
                    ? 'border-accent bg-accent text-white shadow-theme-btn dark:border-accent dark:bg-accent dark:text-canvas'
                    : 'border-hairline bg-subtle text-ink-muted hover:text-ink dark:border-hairline dark:bg-subtle dark:text-ink-muted'
                }`}
              >
                {tab.label}
              </button>
            );
          })}
        </div>
      </section>

      {loading ? (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {[1, 2, 3, 4].map((n) => (
            <div
              key={n}
              className="h-28 animate-pulse rounded-theme-card border border-hairline bg-surface/70 dark:border-hairline dark:bg-surface/70"
            />
          ))}
        </div>
      ) : data && data.items.length > 0 ? (
        <>
          <div className="px-1 font-mono text-xs text-ink-muted dark:text-ink-muted">
            本分類共 {formatNumber(data.total)} 筆項目
          </div>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {data.items.map((item) => {
              const codeLabel = item.canonical_code || `#${item.video_id}`;
              return (
                <article
                  key={item.video_id}
                  className="velvet-card-hover flex items-center gap-3 rounded-theme-card border border-hairline bg-surface p-3 shadow-theme-card dark:border-hairline dark:bg-surface"
                >
                  <div
                    role="button"
                    tabIndex={0}
                    onClick={() => onOpenVideo(item.video_id)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault();
                        onOpenVideo(item.video_id);
                      }
                    }}
                    className="aspect-[3/2] w-28 shrink-0 cursor-pointer overflow-hidden rounded-theme-media bg-subtle dark:bg-subtle"
                  >
                    <CoverImage
                      coverFileId={item.primary_cover_file_id}
                      coverVer={item.primary_cover_ver}
                      webCoverUrl={item.web_cover_url}
                      canonicalCode={item.canonical_code}
                      width={280}
                      alt={codeLabel}
                      className="h-full w-full"
                    />
                  </div>
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-xs font-semibold text-accent dark:text-accent">
                        {codeLabel}
                      </span>
                      <span className="font-mono text-[11px] tabular-nums text-ink-muted dark:text-ink-muted">
                        {formatBytes(item.nas_total_bytes)}
                      </span>
                    </div>
                    <div className="line-clamp-1 text-xs font-medium text-ink dark:text-ink">
                      {item.title || item.primary_video_filename || '（尚未命名）'}
                    </div>
                    <div className="flex items-center gap-2 pt-1">
                      <button
                        type="button"
                        onClick={() => onOpenVideo(item.video_id)}
                        className="tactile-press rounded-theme-pill border border-hairline bg-subtle px-2.5 py-1 text-[11px] font-medium text-ink hover:border-accent/50 dark:border-hairline dark:bg-subtle dark:text-ink"
                      >
                        編輯元數據
                      </button>
                      {item.code_status !== 'coded' && (
                        <button
                          type="button"
                          onClick={() => onOpenPromote(item.video_id)}
                          className="tactile-press rounded-theme-pill bg-accent px-2.5 py-1 text-[11px] font-semibold text-white shadow-theme-btn dark:bg-accent dark:text-canvas"
                        >
                          轉正歸檔
                        </button>
                      )}
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
          <PaginationBar
            page={data.page}
            totalPages={data.total_pages}
            total={data.total}
            elapsedMs={data.elapsed_ms}
            onChangePage={setPage}
          />
        </>
      ) : (
        <div className="rounded-theme-card border border-dashed border-hairline bg-surface p-10 text-center text-sm text-ink-muted dark:border-hairline dark:bg-surface dark:text-ink-muted">
          {EMPTY_MESSAGES.triageEmpty}
        </div>
      )}
    </div>
  );
};

export default TriagePage;
