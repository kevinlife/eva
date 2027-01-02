import React from 'react';
import { Link, useLocation } from 'react-router-dom';
import {
  Film,
  FolderSearch,
  HardDrive,
  Moon,
  RefreshCw,
  Search,
  Sparkles,
  Sun,
  Wrench,
} from 'lucide-react';
import {
  APP_BRAND,
  NAV_ITEMS,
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
  readonly onToggleColorMode: () => void;
  readonly onChangePathMode: (mode: PathMode) => void;
  readonly onOpenScanModal: () => void;
}

export const TopNavBar: React.FC<TopNavBarProps> = ({
  colorMode,
  pathMode,
  overview,
  scanRunning,
  readonlyMode = false,
  onToggleColorMode,
  onChangePathMode,
  onOpenScanModal,
}) => {
  const location = useLocation();
  const visibleNavItems = readonlyMode
    ? NAV_ITEMS.filter((i) => i.to !== '/triage').map((i) =>
        i.to === '/ops' ? { ...i, label: '典藏統計' } : i
      )
    : NAV_ITEMS;

  const renderNavIcon = (icon: 'search' | 'folder' | 'triage' | 'ops') => {
    switch (icon) {
      case 'search':
        return <Search className="h-4 w-4" />;
      case 'folder':
        return <FolderSearch className="h-4 w-4" />;
      case 'triage':
        return <Sparkles className="h-4 w-4" />;
      case 'ops':
        return <Wrench className="h-4 w-4" />;
    }
  };

  return (
    <header className="sticky top-0 z-30 w-full px-3 pt-2.5 sm:px-5 sm:pt-3">
      <div className="mx-auto flex max-w-stage items-center justify-between gap-2 rounded-theme-card border border-hairline bg-surface/85 px-3.5 py-2.5 shadow-theme-card backdrop-blur-xl transition-all dark:border-hairline dark:bg-surface/85 sm:px-5">
        {/* 品牌 Logo（永遠為 <Link to="/"> 方便桌面與平板隨時回首頁） */}
        <Link
          to="/"
          className="group flex min-w-0 items-center gap-2.5 focus:outline-none"
        >
          <span className="rhapsody-orb-badge flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-white shadow-theme-btn">
            <Film className="h-4 w-4" />
          </span>
          <div className="min-w-0">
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
          </div>
        </Link>

        {/* 桌面與平板中段導覽分頁 */}
        <nav
          aria-label="主導覽列"
          className="hidden items-center gap-1 md:flex"
        >
          {visibleNavItems.map((item) => {
            const active =
              item.to === '/'
                ? location.pathname === '/'
                : location.pathname.startsWith(item.to);
            return (
              <Link
                key={item.to}
                to={item.to}
                className={`tactile-press relative flex items-center gap-1.5 rounded-full px-3 py-1.5 text-sm font-medium transition-colors ${
                  active
                    ? 'bg-accent text-white shadow-theme-btn dark:bg-accent dark:text-canvas'
                    : 'text-ink-muted hover:bg-subtle hover:text-ink dark:text-ink-muted dark:hover:bg-subtle dark:hover:text-ink'
                }`}
              >
                {renderNavIcon(item.icon)}
                <span>{item.label}</span>
              </Link>
            );
          })}
        </nav>

        {/* 右側控制列：路徑格式、亮暗模式、NAS 掃描 */}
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

          {/* NAS 掃描按鈕（唯讀查詢模式自動隱藏） */}
          {!readonlyMode && (
            <button
              type="button"
              onClick={onOpenScanModal}
              title="執行 NAS 增量掃描"
              className="tactile-press flex items-center gap-1.5 rounded-theme-pill bg-accent px-3 py-1.5 text-xs font-semibold text-white shadow-theme-btn hover:bg-accent-deep dark:bg-accent dark:text-canvas dark:hover:bg-accent-deep"
            >
              {scanRunning ? (
                <RefreshCw className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <HardDrive className="h-3.5 w-3.5" />
              )}
              <span className="hidden sm:inline">
                {scanRunning ? '掃描中' : 'NAS 掃描'}
              </span>
            </button>
          )}
        </div>
      </div>
    </header>
  );
};

export default TopNavBar;
