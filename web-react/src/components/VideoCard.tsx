import React from 'react';
import { Copy, FolderOpen, Magnet, Star } from 'lucide-react';
import { formatBytes } from '../data/mockData';
import type { PathMode, VideoCardItem } from '../types/eva';
import CoverImage from './CoverImage';
import VideoBadges from './VideoBadges';

export interface VideoCardProps {
  readonly item: VideoCardItem;
  readonly variant: 'grid' | 'list' | 'mobile';
  readonly pathMode: PathMode;
  readonly selected?: boolean;
  readonly showCover?: boolean;
  readonly readonlyMode?: boolean;
  readonly onSelect: (videoId: number) => void;
  readonly onSelectActor: (actorName: string) => void;
  readonly onToggleFavorite?: (videoId: number, nextFavorite: boolean) => void;
  readonly onCopyText: (text: string, label: string) => void;
}

export const VideoCard: React.FC<VideoCardProps> = ({
  item,
  variant,
  pathMode,
  selected = false,
  showCover = true,
  readonlyMode = false,
  onSelect,
  onSelectActor,
  onToggleFavorite,
  onCopyText,
}) => {
  const codeLabel = item.canonical_code || `#${item.video_id}`;
  const isFav = Boolean(item.is_favorite);
  const isLtx = item.nas_has_ltx || item.mag_has_ltx;
  const is4k = item.nas_has_4k || item.mag_has_4k;
  const isChSub = item.nas_has_ch_sub || item.mag_has_ch_sub;
  const isUncensored = item.nas_has_uncensored || item.mag_has_uncensored;

  const primaryPath =
    item.primary_video_paths?.[pathMode] ||
    item.primary_video_paths?.linux ||
    item.primary_video_paths?.smb_unc ||
    '';

  const bestMagnetUri = item.best_magnet?.magnet_uri || '';
  const sizeLabel =
    item.nas_total_bytes > 0
      ? formatBytes(item.nas_total_bytes)
      : item.best_magnet?.size_text || formatBytes(item.best_magnet?.size_bytes);

  const handleCopyPath = (e: React.MouseEvent) => {
    e.stopPropagation();
    if (primaryPath) {
      onCopyText(primaryPath, `已複製路徑（${codeLabel}）`);
    }
  };

  const handleCopyMagnet = (e: React.MouseEvent) => {
    e.stopPropagation();
    if (bestMagnetUri) {
      onCopyText(bestMagnetUri, `已複製最佳磁力（${codeLabel}）`);
    }
  };

  const renderFavoriteStar = () => {
    if (!readonlyMode && onToggleFavorite) {
      return (
        <button
          type="button"
          aria-label={isFav ? `取消收藏 ${codeLabel}` : `加入我的最愛 ${codeLabel}`}
          aria-pressed={isFav}
          title={isFav ? '點擊取消我的最愛' : '點擊加入我的最愛'}
          onClick={(e) => {
            e.stopPropagation();
            onToggleFavorite(item.video_id, !isFav);
          }}
          className={`tactile-press -ml-1 -mt-0.5 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full transition-colors ${
            isFav
              ? 'text-gold hover:bg-gold-soft dark:text-gold dark:hover:bg-gold-soft'
              : 'text-ink-muted/55 hover:bg-gold-soft hover:text-gold dark:text-ink-muted/55 dark:hover:bg-gold-soft dark:hover:text-gold'
          }`}
        >
          <Star className={`h-4 w-4 ${isFav ? 'fill-current' : ''}`} />
        </button>
      );
    }
    if (isFav) {
      return (
        <span
          title="已加入我的最愛"
          className="mt-0.5 inline-flex shrink-0 items-center justify-center text-gold dark:text-gold"
        >
          <Star className="h-4 w-4 fill-current" />
        </span>
      );
    }
    return null;
  };

  // 清單列 / Pixel Fold 11 展開雙欄左面板 / 行動端拇指友善卡片
  if (variant === 'list' || variant === 'mobile') {
    const isMobile = variant === 'mobile';
    return (
      <article
        role="button"
        tabIndex={0}
        onClick={() => onSelect(item.video_id)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            onSelect(item.video_id);
          }
        }}
        className={`group relative flex cursor-pointer items-center gap-3 overflow-hidden rounded-theme-card border bg-surface p-3 shadow-theme-card transition-all dark:bg-surface ${
          selected
            ? 'border-accent ring-1 ring-accent/35 dark:border-accent'
            : 'border-hairline hover:border-accent/40 dark:border-hairline'
        }`}
      >
        {showCover && (
          <div
            className={`relative shrink-0 overflow-hidden rounded-theme-media bg-subtle dark:bg-subtle ${
              isMobile ? 'aspect-[3/2] w-28' : 'aspect-[3/2] w-28 sm:w-32'
            }`}
          >
            <CoverImage
              coverFileId={item.primary_cover_file_id}
              coverVer={item.primary_cover_ver}
              webCoverUrl={item.web_cover_url}
              canonicalCode={item.canonical_code}
              subtitle={item.nas_roots[0] || null}
              width={320}
              alt={item.title || codeLabel}
              className="h-full w-full group-hover:scale-105"
            />
          </div>
        )}

        <div className="min-w-0 flex-1 space-y-1.5">
          <div className="flex flex-wrap items-center justify-between gap-1.5">
            <span className="font-mono text-xs font-semibold tracking-wide text-accent dark:text-accent">
              {codeLabel}
            </span>
            <div className="flex items-center gap-2 font-mono text-[11px] tabular-nums text-ink-muted dark:text-ink-muted">
              {item.max_rating != null && (
                <span className="inline-flex items-center gap-0.5 text-gold dark:text-gold">
                  <Star className="h-3 w-3 fill-current" />
                  {item.max_rating.toFixed(2)}
                </span>
              )}
              {item.release_date && <span>{item.release_date}</span>}
            </div>
          </div>

          <div className="flex items-start gap-1">
            {renderFavoriteStar()}
            <h3 className="line-clamp-2 min-w-0 flex-1 font-display text-sm font-semibold leading-snug text-ink dark:text-ink">
              {item.title || `（無片名 · ${codeLabel}）`}
            </h3>
          </div>

          <VideoBadges
            hasNasStock={item.has_nas_stock}
            hasMagnet={item.has_magnet}
            isLtx={isLtx}
            is4k={is4k}
            isChSub={isChSub}
            isUncensored={isUncensored}
            isLocked={item.is_metadata_locked}
            magnetCount={item.magnet_count}
            compact
          />

          <div className="flex items-center justify-between gap-2 pt-0.5">
            <div className="flex min-w-0 flex-wrap items-center gap-1.5">
              {item.actors.slice(0, 2).map((actor) => (
                <button
                  key={actor}
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onSelectActor(actor);
                  }}
                  className="truncate rounded-theme-pill bg-subtle px-2 py-0.5 text-[11px] text-ink-muted hover:bg-accent-soft hover:text-accent dark:bg-subtle dark:text-ink-muted dark:hover:text-accent"
                >
                  {actor}
                </button>
              ))}
              <span className="font-mono text-[11px] tabular-nums text-ink-muted dark:text-ink-muted">
                {sizeLabel}
              </span>
            </div>

            {/* 一鍵複製路徑／磁力觸感按鈕 */}
            <div className="flex shrink-0 items-center gap-1.5">
              {primaryPath && (
                <button
                  type="button"
                  onClick={handleCopyPath}
                  title="複製 NAS 實體路徑"
                  aria-label={`複製 ${codeLabel} 實體路徑`}
                  className="tactile-press flex h-8 w-8 items-center justify-center rounded-theme-pill border border-hairline bg-subtle text-ink-muted shadow-theme-btn hover:border-stock/50 hover:text-stock dark:border-hairline dark:bg-subtle dark:text-ink-muted dark:hover:text-stock"
                >
                  <FolderOpen className="h-3.5 w-3.5" />
                </button>
              )}
              {bestMagnetUri && (
                <button
                  type="button"
                  onClick={handleCopyMagnet}
                  title="複製最佳磁力連結"
                  aria-label={`複製 ${codeLabel} 最佳磁力`}
                  className="tactile-press flex h-8 w-8 items-center justify-center rounded-theme-pill border border-magnet/30 bg-magnet-soft text-magnet shadow-theme-btn hover:bg-magnet hover:text-white dark:border-magnet/40 dark:bg-magnet-soft dark:text-magnet dark:hover:text-canvas"
                >
                  <Magnet className="h-3.5 w-3.5" />
                </button>
              )}
            </div>
          </div>
        </div>
      </article>
    );
  }

  // 桌面居中卡片網格（28px 溫潤治癒卡）
  return (
    <article
      role="button"
      tabIndex={0}
      onClick={() => onSelect(item.video_id)}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          onSelect(item.video_id);
        }
      }}
      className={`group flex cursor-pointer flex-col overflow-hidden rounded-theme-card border bg-surface p-3 shadow-theme-card transition-all duration-200 dark:bg-surface ${
        selected
          ? 'border-accent ring-2 ring-accent/30 dark:border-accent'
          : 'border-hairline hover:-translate-y-0.5 hover:border-accent/45 dark:border-hairline'
      }`}
    >
      {showCover ? (
        /* 封面圖框 */
        <div className="relative aspect-[3/2] w-full overflow-hidden rounded-theme-media bg-subtle dark:bg-subtle">
          <CoverImage
            coverFileId={item.primary_cover_file_id}
            coverVer={item.primary_cover_ver}
            webCoverUrl={item.web_cover_url}
            canonicalCode={item.canonical_code}
            subtitle={item.nas_roots.join(' · ') || null}
            width={560}
            alt={item.title || codeLabel}
            className="h-full w-full group-hover:scale-105"
          />

          {/* 左上番號膠囊 */}
          <span className="absolute left-2.5 top-2.5 rounded-theme-pill border border-hairline/40 bg-surface/90 px-2.5 py-0.5 font-mono text-xs font-semibold tracking-wide text-ink shadow-sm backdrop-blur-md dark:bg-canvas/85 dark:text-ink">
            {codeLabel}
          </span>

          {/* 右上評分或在庫綠點 */}
          {item.max_rating != null ? (
            <span className="absolute right-2.5 top-2.5 inline-flex items-center gap-1 rounded-theme-pill border border-gold/40 bg-canvas/85 px-2 py-0.5 font-mono text-[11px] font-semibold tabular-nums text-gold backdrop-blur-md dark:bg-canvas/85 dark:text-gold">
              <Star className="h-3 w-3 fill-current" />
              {item.max_rating.toFixed(2)}
            </span>
          ) : (
            item.has_nas_stock && (
              <span
                title="NAS 在庫"
                className="absolute right-3 top-3 h-2.5 w-2.5 rounded-full bg-stock ring-4 ring-surface/80 dark:bg-stock dark:ring-canvas/70"
              />
            )
          )}
        </div>
      ) : (
        /* 無圖緊湊標頭列：保留番號、評分與在庫狀態 */
        <div className="flex items-center justify-between gap-2 px-1 pt-0.5">
          <span className="rounded-theme-pill border border-hairline/60 bg-subtle px-2.5 py-0.5 font-mono text-xs font-semibold tracking-wide text-accent dark:border-hairline dark:bg-subtle dark:text-accent">
            {codeLabel}
          </span>
          {item.max_rating != null ? (
            <span className="inline-flex items-center gap-1 rounded-theme-pill border border-gold/40 bg-gold-soft px-2 py-0.5 font-mono text-[11px] font-semibold tabular-nums text-gold dark:bg-gold-soft dark:text-gold">
              <Star className="h-3 w-3 fill-current" />
              {item.max_rating.toFixed(2)}
            </span>
          ) : (
            item.has_nas_stock && (
              <span
                title="NAS 在庫"
                className="h-2.5 w-2.5 rounded-full bg-stock ring-2 ring-stock-soft dark:bg-stock dark:ring-stock-soft"
              />
            )
          )}
        </div>
      )}

      {/* 卡片資訊主體 */}
      <div className={`${showCover ? 'mt-3' : 'mt-2'} flex flex-1 flex-col gap-2 px-1`}>
        <VideoBadges
          hasNasStock={item.has_nas_stock}
          hasMagnet={item.has_magnet}
          isLtx={isLtx}
          is4k={is4k}
          isChSub={isChSub}
          isUncensored={isUncensored}
          isLocked={item.is_metadata_locked}
          magnetCount={item.magnet_count}
          compact
        />

        <div className="flex min-h-[2.5rem] items-start gap-1">
          {renderFavoriteStar()}
          <h3 className="line-clamp-2 min-w-0 flex-1 font-display text-[15px] font-semibold leading-snug text-ink transition-colors group-hover:text-accent dark:text-ink">
            {item.title || `（無片名 · ${codeLabel}）`}
          </h3>
        </div>

        {/* 演員標籤 */}
        <div className="flex flex-wrap items-center gap-1.5">
          {item.actors.length > 0 ? (
            item.actors.slice(0, 3).map((actor) => (
              <button
                key={actor}
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  onSelectActor(actor);
                }}
                className="rounded-theme-pill border border-hairline bg-subtle px-2 py-0.5 text-[11px] font-medium text-ink-muted transition-colors hover:border-accent/40 hover:text-accent dark:border-hairline dark:bg-subtle dark:text-ink-muted dark:hover:text-accent"
              >
                {actor}
              </button>
            ))
          ) : (
            <span className="text-[11px] text-ink-muted/70 dark:text-ink-muted/70">
              {item.maker || '尚無演員資料'}
            </span>
          )}
        </div>

        {/* 卡片底部：容量／發行日 ＋ 一鍵操作鈕 */}
        <div className="mt-auto flex items-center justify-between gap-2 border-t border-hairline/70 pt-2.5 dark:border-hairline/70">
          <div className="flex min-w-0 items-center gap-2 font-mono text-[11px] tabular-nums text-ink-muted dark:text-ink-muted">
            <span className="font-medium text-ink dark:text-ink">{sizeLabel}</span>
            {item.release_date && (
              <span className="truncate">{item.release_date}</span>
            )}
          </div>

          <div className="flex shrink-0 items-center gap-1.5">
            {primaryPath && (
              <button
                type="button"
                onClick={handleCopyPath}
                title="複製 NAS 實體路徑"
                className="tactile-press inline-flex items-center gap-1 rounded-theme-pill border border-hairline bg-subtle px-2.5 py-1 text-[11px] font-medium text-ink-muted shadow-theme-btn hover:border-stock/50 hover:text-stock dark:border-hairline dark:bg-subtle dark:text-ink-muted dark:hover:text-stock"
              >
                <Copy className="h-3 w-3" />
                <span>路徑</span>
              </button>
            )}
            {bestMagnetUri && (
              <button
                type="button"
                onClick={handleCopyMagnet}
                title="複製最佳磁力連結"
                className="tactile-press inline-flex items-center gap-1 rounded-theme-pill border border-magnet/30 bg-magnet-soft px-2.5 py-1 text-[11px] font-semibold text-magnet shadow-theme-btn hover:bg-magnet hover:text-white dark:border-magnet/40 dark:bg-magnet-soft dark:text-magnet dark:hover:text-canvas"
              >
                <Magnet className="h-3 w-3" />
                <span>磁力</span>
              </button>
            )}
          </div>
        </div>
      </div>
    </article>
  );
};

export default VideoCard;
