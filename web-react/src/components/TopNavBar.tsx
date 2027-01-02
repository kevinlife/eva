import React from 'react';
import { Link } from 'react-router-dom';
import {
  Film,
  Moon,
  RefreshCw,
  Sun,
  Wrench,
} from 'lucide-react';
import {
  APP_BRAND,
  PATH_MODE_OPTIONS,
  formatNumber,
} from '../data/mockData';
import type { ColorMode, OverviewStatsResponse, PathMode } from '../types/eva';

export interface TopNavBarProps {
  readonly colorMode: ColorMode;
  readonly pathMode: PathMode;
  readonly overview: OverviewStatsResponse | null;
  readonly scanRunning: boolean;
  readonly readonlyMode?: boolean;
  readonly showHomeCovers: boolean;
  readonly onToggleHomeCovers: () => void;
  readonly onToggleColorMode: () => void;
  readonly onChangePathMode: (mode: PathMode) => void;
}

export const TopNavBar: React.FC<TopNavBarProps> = ({
  colorMode,
  pathMode,
  overview,
  scanRunning,
  readonlyMode = false,
  showHomeCovers,
  onToggleHomeCovers,
  onToggleColorMode,
  onChangePathMode,
}) => {
  return (
    <header className="sticky top-0 z-30 w-full px-3 pt-2.5 sm:px-5 sm:pt-3">
      <div className="mx-auto flex max-w-stage items-center justify-between gap-2 rounded-theme-card border border-hairline bg-surface/85 px-3.5 py-2.5 shadow-theme-card backdrop-blur-xl transition-all dark:border-hairline dark:bg-surface/85 sm:px-5">
        {/* 左側控制：圓形膠捲圖標切換首頁縮圖顯示；品牌文字點擊返回首頁 */}
        <div className="flex min-w-0 items-center gap-2.5">
          <button
            type="button"
            onClick={onToggleHomeCovers}
            aria-pressed={showHomeCovers}
            aria-label={showHomeCovers ? '隱藏首頁縮圖' : '顯示首頁縮圖'}
            title={
              showHomeCovers
                ? '已顯示首頁縮圖（點擊隱藏）'
                : '已隱藏首頁縮圖（點擊顯示）'
            }
            className={`rhapsody-orb-badge tactile-press flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-white focus:outline-none ${
              showHomeCovers ? 'rhapsody-orb-badge-glow' : 'shadow-theme-btn'
            }`}
          >
            <Film className="h-4 w-4" />
          </button>
          <Link
            to="/"
            className="group min-w-0 focus:outline-none"
          >
            <div className="truncate font-display text-base font-bold tracking-tight text-ink transition-colors group-hover:text-accent dark:text-ink sm:text-lg">
              {APP_BRAND.title}
            </div>
            <div className="hidden truncate font-mono text-[10px] tracking-wider text-ink-muted dark:text-ink-muted xl:block">
              {overview
                ? `${formatNumber(overview.counts.total_videos)} WORKS · ${formatNumber(
                    overview.counts.nas_video_files
                  )} NAS`
                : APP_BRAND.subtitleHealing}
            </div>
          </Link>
        </div>

        {/* 右側控制列：路徑格式、亮暗模式、系統維運 */}
        <div className="flex shrink-0 items-center gap-1.5 sm:gap-2">
          {/* 路徑格式切換（平板與桌面顯示） */}
          <div
            role="group"
            aria-label="路徑顯示格式"
            className="hidden items-center rounded-theme-pill border border-hairline bg-subtle p-0.5 dark:border-hairline dark:bg-subtle lg:flex"
          >
            {PATH_MODE_OPTIONS.map((opt) => {
              const selected = pathMode === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => onChangePathMode(opt.id)}
                  className={`rounded-theme-pill px-2 py-1 font-mono text-[11px] font-medium transition-all ${
                    selected
                      ? 'bg-surface text-ink shadow-sm dark:bg-surface dark:text-ink'
                      : 'text-ink-muted hover:text-ink dark:text-ink-muted dark:hover:text-ink'
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>

          {/* 淺色／深夜模式切換 */}
          <button
            type="button"
            onClick={onToggleColorMode}
            aria-label="切換淺色或深色模式"
            title={colorMode === 'dark' ? '切換至淺色模式' : '切換至深色模式'}
            className="tactile-press flex h-9 w-9 items-center justify-center rounded-theme-pill border border-hairline bg-subtle text-ink shadow-theme-btn hover:border-accent/50 dark:border-hairline dark:bg-subtle dark:text-ink"
          >
            {colorMode === 'dark' ? (
              <Sun className="h-4 w-4 text-gold dark:text-gold" />
            ) : (
              <Moon className="h-4 w-4 text-ink-muted dark:text-ink-muted" />
            )}
          </button>

          {/* 系統維運入口（唯讀模式顯示「典藏統計」，內含舊路徑反查、待識別轉正與 NAS 掃描） */}
          <Link
            to="/ops"
            title={readonlyMode ? '典藏統計' : '系統維運（含舊路徑反查、待識別轉正、NAS 掃描）'}
            className="tactile-press flex items-center gap-1.5 rounded-theme-pill bg-accent px-3 py-1.5 text-xs font-semibold text-white shadow-theme-btn hover:bg-accent-deep dark:bg-accent dark:text-canvas dark:hover:bg-accent-deep"
          >
            {scanRunning && !readonlyMode ? (
              <RefreshCw className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Wrench className="h-3.5 w-3.5" />
            )}
            <span>{readonlyMode ? '典藏統計' : scanRunning ? '掃描中' : '系統維運'}</span>
          </Link>
        </div>
      </div>
    </header>
  );
};

export default TopNavBar;
