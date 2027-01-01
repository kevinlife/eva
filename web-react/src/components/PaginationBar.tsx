import React from 'react';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { APP_BRAND, formatNumber } from '../data/mockData';

export interface PaginationBarProps {
  readonly page: number;
  readonly totalPages: number;
  readonly total: number;
  readonly elapsedMs?: number;
  readonly onChangePage: (page: number) => void;
}

export const PaginationBar: React.FC<PaginationBarProps> = ({
  page,
  totalPages,
  total,
  elapsedMs,
  onChangePage,
}) => {
  const buildPages = (): readonly (number | 'ellipsis')[] => {
    if (totalPages <= 7) {
      return Array.from({ length: totalPages }, (_, i) => i + 1);
    }
    const items: (number | 'ellipsis')[] = [1];
    if (page > 3) items.push('ellipsis');
    const start = Math.max(2, page - 1);
    const end = Math.min(totalPages - 1, page + 1);
    for (let p = start; p <= end; p++) items.push(p);
    if (page < totalPages - 2) items.push('ellipsis');
    items.push(totalPages);
    return items;
  };

  return (
    <footer className="mt-6 flex flex-col items-center justify-between gap-3 border-t border-hairline/70 pt-5 dark:border-hairline/70 sm:flex-row">
      <div className="font-mono text-xs tabular-nums text-ink-muted dark:text-ink-muted">
        共 {formatNumber(total)} 筆作品
        {elapsedMs !== undefined && ` · 查詢耗時 ${elapsedMs.toFixed(1)} ms`}
      </div>

      {totalPages > 1 && (
        <nav aria-label="分頁導覽" className="flex items-center gap-1.5">
          <button
            type="button"
            disabled={page <= 1}
            onClick={() => onChangePage(page - 1)}
            aria-label="上一頁"
            className="tactile-press flex h-9 w-9 items-center justify-center rounded-theme-pill border border-hairline bg-surface text-ink shadow-theme-btn disabled:cursor-not-allowed disabled:opacity-40 dark:border-hairline dark:bg-surface dark:text-ink"
          >
            <ChevronLeft className="h-4 w-4" />
          </button>

          {buildPages().map((entry, idx) =>
            entry === 'ellipsis' ? (
              <span
                key={`e-${idx}`}
                className="px-1.5 font-mono text-xs text-ink-muted dark:text-ink-muted"
              >
                …
              </span>
            ) : (
              <button
                key={entry}
                type="button"
                onClick={() => onChangePage(entry)}
                aria-current={entry === page ? 'page' : undefined}
                className={`tactile-press flex h-9 min-w-[2.25rem] items-center justify-center rounded-theme-pill border px-2 font-mono text-xs font-semibold tabular-nums shadow-theme-btn transition-all ${
                  entry === page
                    ? 'border-accent bg-accent text-white dark:border-accent dark:bg-accent dark:text-canvas'
                    : 'border-hairline bg-surface text-ink-muted hover:border-accent/50 hover:text-ink dark:border-hairline dark:bg-surface dark:text-ink-muted'
                }`}
              >
                {entry}
              </button>
            )
          )}

          <button
            type="button"
            disabled={page >= totalPages}
            onClick={() => onChangePage(page + 1)}
            aria-label="下一頁"
            className="tactile-press flex h-9 w-9 items-center justify-center rounded-theme-pill border border-hairline bg-surface text-ink shadow-theme-btn disabled:cursor-not-allowed disabled:opacity-40 dark:border-hairline dark:bg-surface dark:text-ink"
          >
            <ChevronRight className="h-4 w-4" />
          </button>
        </nav>
      )}

      <div className="hidden text-[11px] text-ink-muted dark:text-ink-muted lg:block">
        {APP_BRAND.footerTagline}
      </div>
    </footer>
  );
};

export default PaginationBar;
