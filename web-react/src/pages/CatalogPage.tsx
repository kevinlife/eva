import React, { useEffect } from 'react';
import { useSearchParams } from 'react-router-dom';
import { APP_BRAND, EMPTY_MESSAGES, formatNumber } from '../data/mockData';
import type {
  LayoutMode,
  OverviewStatsResponse,
  PathMode,
  PlayMediaTarget,
  SearchQueryParams,
  SearchResponse,
  VideoDetailResponse,
  VideoPatchPayload,
  ViewportProfile,
} from '../types/eva';
import DetailInspector from '../components/DetailInspector';
import PaginationBar from '../components/PaginationBar';
import SearchFilterBar from '../components/SearchFilterBar';
import StatsRibbon from '../components/StatsRibbon';
import VideoCard from '../components/VideoCard';

export interface CatalogPageProps {
  readonly pathMode: PathMode;
  readonly layoutMode: LayoutMode;
  readonly viewport: ViewportProfile;
  readonly overview: OverviewStatsResponse | null;
  readonly query: SearchQueryParams;
  readonly result: SearchResponse | null;
  readonly loading: boolean;
  readonly error: string | null;
  readonly selectedVideoId: number | null;
  readonly detail: VideoDetailResponse | null;
  readonly detailLoading: boolean;
  readonly detailSaving: boolean;
  readonly detailError: string | null;
  readonly readonlyMode?: boolean;
  readonly showHomeCovers?: boolean;
  readonly onUpdateFilter: <K extends keyof SearchQueryParams>(
    key: K,
    value: SearchQueryParams[K]
  ) => void;
  readonly onApplyFacetFilter: (facet: {
    readonly actor?: string;
    readonly maker?: string;
    readonly series?: string;
    readonly code_prefix?: string;
  }) => void;
  readonly onResetFilters: () => void;
  readonly onChangeLayoutMode: (mode: LayoutMode) => void;
  readonly onOpenVideo: (videoId: number) => void;
  readonly onSaveMetadata: (payload: VideoPatchPayload) => Promise<void>;
  readonly onCoverFilled?: (videoId: number) => void;
  readonly onOpenIntake?: (videoId: number) => void;
  readonly onPlayMedia?: (target: PlayMediaTarget) => void;
  readonly onToggleFavorite?: (videoId: number, nextFavorite: boolean) => void;
  readonly onCopyText: (text: string, label: string) => void;
  readonly onNotify?: (message: string, tone?: 'info' | 'success' | 'error') => void;
}

export const CatalogPage: React.FC<CatalogPageProps> = ({
  pathMode,
  layoutMode,
  viewport,
  overview,
  query,
  result,
  loading,
  error,
  selectedVideoId,
  detail,
  detailLoading,
  detailSaving,
  detailError,
  readonlyMode = false,
  showHomeCovers = false,
  onUpdateFilter,
  onApplyFacetFilter,
  onResetFilters,
  onChangeLayoutMode,
  onOpenVideo,
  onSaveMetadata,
  onCoverFilled,
  onOpenIntake,
  onPlayMedia,
  onToggleFavorite,
  onCopyText,
  onNotify,
}) => {
  const [searchParams, setSearchParams] = useSearchParams();

  // 支援外部連結帶入 ?actor= / ?maker= / ?series= / ?code_prefix= 快速篩選（自動切至全部作品）
  useEffect(() => {
    const actorParam = searchParams.get('actor');
    const makerParam = searchParams.get('maker');
    const seriesParam = searchParams.get('series');
    const prefixParam = searchParams.get('code_prefix');
    if (!actorParam && !makerParam && !seriesParam && !prefixParam) return;
    onApplyFacetFilter({
      actor: actorParam ?? '',
      maker: makerParam ?? '',
      series: seriesParam ?? '',
      code_prefix: prefixParam ?? '',
    });
    const next = new URLSearchParams(searchParams);
    next.delete('actor');
    next.delete('maker');
    next.delete('series');
    next.delete('code_prefix');
    setSearchParams(next, { replace: true });
  }, [searchParams, setSearchParams, onApplyFacetFilter]);

  const isFoldableSplit = viewport === 'foldable' && layoutMode === 'auto';
  const isMobile = viewport === 'mobile';

  // 摺疊雙欄模式下，若尚未選取作品且結果非空，預設選取第一筆於右欄即時展示
  useEffect(() => {
    if (isFoldableSplit && selectedVideoId === null && result && result.items.length > 0) {
      onOpenVideo(result.items[0].video_id);
    }
  }, [isFoldableSplit, selectedVideoId, result, onOpenVideo]);

  const effectiveCardVariant: 'grid' | 'list' | 'mobile' = isMobile
    ? 'mobile'
    : isFoldableSplit || layoutMode === 'list'
      ? 'list'
      : 'grid';

  const handleSelectActor = (actorName: string) => {
    onUpdateFilter('actor', actorName);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const availableRoots = (overview?.storage_roots || []).filter((r) => r.root_id > 0);

  return (
    <div className="space-y-5">
      {/* 風格一桌面居中 Hero 標題（置中於呼吸光球之上）；行動端與摺疊雙欄則精簡節省垂直空間 */}
      {viewport === 'desktop' && (
        <section className="pt-2 text-center">
          <h1 className="font-display text-2xl font-bold tracking-tight text-ink dark:text-ink sm:text-3xl">
            {APP_BRAND.subtitleHealing}
          </h1>
          <p className="mx-auto mt-1.5 max-w-2xl text-xs leading-relaxed text-ink-muted dark:text-ink-muted sm:text-sm">
            {APP_BRAND.heroDescription}
          </p>
        </section>
      )}

      {/* 統計總覽條（桌面 4 格有機/典藏小卡，行動端與摺疊屏為單行緊湊摘要條） */}
      <StatsRibbon
        overview={overview}
        compact={viewport !== 'desktop'}
        onQuickFilterStock={() => onUpdateFilter('stock', 'in_stock')}
        onQuickFilterMagnet={() => onUpdateFilter('stock', 'magnet_only')}
      />

      {/* 搜尋與篩選控制列 */}
      <SearchFilterBar
        query={query}
        layoutMode={layoutMode}
        isFoldableViewport={viewport === 'foldable'}
        availableRoots={availableRoots}
        seriesZh={result?.series_zh}
        onUpdateFilter={onUpdateFilter}
        onResetFilters={onResetFilters}
        onChangeLayoutMode={onChangeLayoutMode}
      />

      {error && (
        <div className="rounded-theme-card border border-danger/40 bg-danger-soft px-4 py-3 text-sm text-danger dark:border-danger/40 dark:bg-danger-soft dark:text-danger">
          查詢發生錯誤：{error}
        </div>
      )}

      {/* 主內容區：平板 / Pixel Fold 11 展開雙欄 vs 桌面居中網格／行動端卡片流 */}
      {isFoldableSplit ? (
        <div className="grid grid-cols-12 items-start gap-5">
          {/* 左欄（46%）：檢索清單與分頁 */}
          <div className="col-span-5 space-y-3">
            <div className="flex items-center justify-between px-1 font-mono text-xs text-ink-muted dark:text-ink-muted">
              <span>
                找到 {formatNumber(result?.total ?? 0)} 部作品
                {result ? ` · ${result.elapsed_ms.toFixed(1)} ms` : ''}
              </span>
              <span>雙欄檢視模式</span>
            </div>

            {loading ? (
              <div className="space-y-3">
                {[1, 2, 3, 4, 5].map((n) => (
                  <div
                    key={n}
                    className="h-28 animate-pulse rounded-theme-card border border-hairline bg-surface/70 dark:border-hairline dark:bg-surface/70"
                  />
                ))}
              </div>
            ) : result && result.items.length > 0 ? (
              <div className="space-y-2.5">
                {result.items.map((item) => (
                  <VideoCard
                    key={item.video_id}
                    item={item}
                    variant="list"
                    pathMode={pathMode}
                    selected={selectedVideoId === item.video_id}
                    showCover={showHomeCovers}
                    readonlyMode={readonlyMode}
                    onSelect={onOpenVideo}
                    onSelectActor={handleSelectActor}
                    onToggleFavorite={onToggleFavorite}
                    onCopyText={onCopyText}
                  />
                ))}
              </div>
            ) : (
              <div className="rounded-theme-card border border-dashed border-hairline bg-surface p-8 text-center text-sm text-ink-muted dark:border-hairline dark:bg-surface dark:text-ink-muted">
                {EMPTY_MESSAGES.noResults}
              </div>
            )}

            {result && (
              <PaginationBar
                page={result.page}
                totalPages={result.total_pages}
                total={result.total}
                elapsedMs={result.elapsed_ms}
                onChangePage={(p) => onUpdateFilter('page', p)}
              />
            )}
          </div>

          {/* 右欄（54%）：摺疊大屏常駐即時詳情檢視器 */}
          <aside className="sticky top-20 col-span-7 max-h-[calc(100dvh-6.25rem)] overflow-hidden rounded-theme-card border border-hairline bg-surface shadow-theme-card dark:border-hairline dark:bg-surface">
            {selectedVideoId !== null ? (
              <div className="h-[calc(100dvh-6.25rem)] overflow-hidden">
                <DetailInspector
                  detail={detail}
                  loading={detailLoading}
                  saving={detailSaving}
                  error={detailError}
                  pathMode={pathMode}
                  readonlyMode={readonlyMode}
                  hideCover={!showHomeCovers}
                  onSelectActor={handleSelectActor}
                  onCopyText={onCopyText}
                  onSaveMetadata={onSaveMetadata}
                  onCoverFilled={onCoverFilled}
                  onOpenIntake={onOpenIntake}
                  onPlayMedia={onPlayMedia}
                  onToggleFavorite={onToggleFavorite}
                  onNotify={onNotify}
                />
              </div>
            ) : (
              <div className="flex h-80 items-center justify-center p-8 text-center text-sm text-ink-muted dark:text-ink-muted">
                {EMPTY_MESSAGES.selectForSplit}
              </div>
            )}
          </aside>
        </div>
      ) : (
        <>
          {loading ? (
            <div
              className={
                effectiveCardVariant === 'grid'
                  ? 'grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4'
                  : 'space-y-3'
              }
            >
              {[1, 2, 3, 4, 5, 6, 7, 8].map((n) => (
                <div
                  key={n}
                  className={`animate-pulse rounded-theme-card border border-hairline bg-surface/70 dark:border-hairline dark:bg-surface/70 ${
                    effectiveCardVariant === 'grid'
                      ? showHomeCovers
                        ? 'h-72'
                        : 'h-44'
                      : 'h-28'
                  }`}
                />
              ))}
            </div>
          ) : result && result.items.length > 0 ? (
            <div
              className={
                effectiveCardVariant === 'grid'
                  ? 'grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3'
                  : 'space-y-3'
              }
            >
              {result.items.map((item) => (
                <VideoCard
                  key={item.video_id}
                  item={item}
                  variant={effectiveCardVariant}
                  pathMode={pathMode}
                  selected={selectedVideoId === item.video_id}
                  showCover={showHomeCovers}
                  readonlyMode={readonlyMode}
                  onSelect={onOpenVideo}
                  onSelectActor={handleSelectActor}
                  onToggleFavorite={onToggleFavorite}
                  onCopyText={onCopyText}
                />
              ))}
            </div>
          ) : (
            <div className="rounded-theme-card border border-dashed border-hairline bg-surface p-10 text-center text-sm text-ink-muted dark:border-hairline dark:bg-surface dark:text-ink-muted">
              {EMPTY_MESSAGES.noResults}
            </div>
          )}

          {result && (
            <PaginationBar
              page={result.page}
              totalPages={result.total_pages}
              total={result.total}
              elapsedMs={result.elapsed_ms}
              onChangePage={(p) => {
                onUpdateFilter('page', p);
                window.scrollTo({ top: 0, behavior: 'smooth' });
              }}
            />
          )}
        </>
      )}
    </div>
  );
};

export default CatalogPage;
