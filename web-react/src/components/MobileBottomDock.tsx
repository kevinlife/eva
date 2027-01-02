import React from 'react';
import { Link, useLocation } from 'react-router-dom';
import { FolderSearch, Search, Sparkles, Wrench } from 'lucide-react';
import { NAV_ITEMS } from '../data/mockData';

export interface MobileBottomDockProps {
  readonly readonlyMode?: boolean;
}

/**
 * 行動裝置與 Pixel Fold 11 摺疊封面屏底部懸浮導覽塢（md 以上自動隱藏）。
 */
export const MobileBottomDock: React.FC<MobileBottomDockProps> = ({
  readonlyMode = false,
}) => {
  const location = useLocation();
  const visibleItems = readonlyMode
    ? NAV_ITEMS.filter((i) => i.to !== '/triage').map((i) =>
        i.to === '/ops' ? { ...i, shortLabel: '統計' } : i
      )
    : NAV_ITEMS;

  const renderIcon = (icon: 'search' | 'folder' | 'triage' | 'ops') => {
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
    <nav
      aria-label="行動端底部導覽"
      className="pb-safe fixed inset-x-0 bottom-0 z-30 px-3 pt-2 md:hidden"
    >
      <div
        className={`mx-auto grid max-w-md gap-1 rounded-theme-card border border-hairline bg-surface/92 p-1.5 shadow-theme-card backdrop-blur-xl dark:border-hairline dark:bg-surface/92 ${
          readonlyMode ? 'grid-cols-3' : 'grid-cols-4'
        }`}
      >
        {visibleItems.map((item) => {
          const active =
            item.to === '/'
              ? location.pathname === '/'
              : location.pathname.startsWith(item.to);
          return (
            <Link
              key={item.to}
              to={item.to}
              className={`tactile-press flex flex-col items-center justify-center gap-0.5 rounded-[20px] py-1.5 text-[11px] font-medium transition-all ${
                active
                  ? 'bg-accent/15 text-accent dark:bg-accent/20 dark:text-accent'
                  : 'text-ink-muted hover:text-ink dark:text-ink-muted dark:hover:text-ink'
              }`}
            >
              {renderIcon(item.icon)}
              <span>{item.shortLabel}</span>
            </Link>
          );
        })}
      </div>
    </nav>
  );
};

export default MobileBottomDock;
