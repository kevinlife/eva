import React, { useEffect, useRef, useState } from 'react';
import {
  ArrowDownWideNarrow,
  ArrowUpNarrowWide,
  Building2,
  Calendar,
  Columns2,
  Layers,
  LayoutGrid,
  List,
  Lock,
  RotateCcw,
  Search,
  SlidersHorizontal,
  Star,
  Tag,
  User,
  X,
} from 'lucide-react';
import {
  formatSeriesBilingual,
  SEARCH_PLACEHOLDERS,
  SORT_FIELD_OPTIONS,
  STOCK_FILTER_OPTIONS,
} from '../data/mockData';
import type {
  LayoutMode,
  SearchQueryParams,
  SortDirection,
  SortField,
  SortOption,
  StockFilter,
} from '../types/eva';

export interface SearchFilterBarProps {
  readonly query: SearchQueryParams;
  readonly layoutMode: LayoutMode;
  readonly isFoldableViewport: boolean;
  readonly availableRoots: readonly { readonly root_code: string; readonly display_name: string }[];
  readonly seriesZh?: string | null;
  readonly onUpdateFilter: <K extends keyof SearchQueryParams>(
    key: K,
    value: SearchQueryParams[K]
  ) => void;
  readonly onResetFilters: () => void;
  readonly onChangeLayoutMode: (mode: LayoutMode) => void;
}

export const SearchFilterBar: React.FC<SearchFilterBarProps> = ({
  query,
  layoutMode,
  isFoldableViewport,
  availableRoots,
  seriesZh,
  onUpdateFilter,
  onResetFilters,
  onChangeLayoutMode,
}) => {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [showAdvanced, setShowAdvanced] = useState(false);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (
        e.key === '/' &&
        document.activeElement?.tagName !== 'INPUT' &&
        document.activeElement?.tagName !== 'TEXTAREA' &&
        document.activeElement?.tagName !== 'SELECT'
      ) {
        e.preventDefault();
        inputRef.current?.focus();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const hasActiveFilters =
    Boolean(query.q.trim()) ||
    query.stock !== 'review' ||
    Boolean(query.date_from) ||
    Boolean(query.date_to) ||
    Boolean(query.root_code) ||
    query.is_ch_sub ||
    query.is_4k ||
    query.is_uncensored ||
    query.is_ltx ||
    query.multi_file ||
    query.code_only ||
    query.has_cover ||
    query.is_favorite ||
    query.is_locked ||
    Boolean(query.code_prefix) ||
    Boolean(query.actor) ||
    Boolean(query.maker) ||
    Boolean(query.series);

  const qualityFlags: readonly {
    readonly key:
      | 'is_ltx'
      | 'is_4k'
      | 'is_uncensored'
      | 'is_ch_sub'
      | 'has_cover'
      | 'multi_file'
      | 'code_only';
    readonly label: string;
    readonly activeTone: string;
  }[] = [
    {
      key: 'is_ltx',
      label: '清晰無碼',
      activeTone: 'border-ltx bg-ltx text-white dark:border-ltx dark:bg-ltx dark:text-canvas',
    },
    {
      key: 'is_4k',
      label: '4K',
      activeTone: 'border-accent bg-accent text-white dark:border-accent dark:bg-accent dark:text-canvas',
    },
    {
      key: 'is_uncensored',
      label: '無碼',
      activeTone: 'border-ltx/70 bg-ltx-soft text-ltx dark:border-ltx/70 dark:bg-ltx-soft dark:text-ltx',
    },
    {
      key: 'is_ch_sub',
      label: '中字',
      activeTone: 'border-gold bg-gold text-white dark:border-gold dark:bg-gold dark:text-canvas',
    },
    {
      key: 'has_cover',
      label: '僅封面',
      activeTone: 'border-stock bg-stock text-white dark:border-stock dark:bg-stock dark:text-canvas',
    },
    {
      key: 'multi_file',
      label: '多檔版本',
      activeTone: 'border-stock bg-stock-soft text-stock dark:border-stock dark:bg-stock-soft dark:text-stock',
    },
    {
      key: 'code_only',
      label: '缺片名',
      activeTone: 'border-accent bg-accent-soft text-accent dark:border-accent dark:bg-accent-soft dark:text-accent',
    },
  ];

  return (
    <section
      aria-label="影片檢索與篩選列"
      className="space-y-3"
    >
      {/* 主搜尋膠囊 / 指令欄 */}
      <div className="relative flex items-center gap-2 rounded-theme-input border border-hairline bg-surface px-4 py-2.5 shadow-theme-input transition-all focus-within:border-accent focus-within:ring-2 focus-within:ring-accent/20 dark:border-hairline dark:bg-surface sm:py-3">
        <Search className="h-4 w-4 shrink-0 text-ink-muted dark:text-ink-muted sm:h-5 sm:w-5" />
        <input
          ref={inputRef}
          type="text"
          value={query.q}
          onChange={(e) => onUpdateFilter('q', e.target.value)}
          placeholder={SEARCH_PLACEHOLDERS.catalog}
          aria-label="搜尋番號、演員、片名或片商"
          className="w-full bg-transparent text-sm text-ink placeholder:text-ink-muted/75 focus:outline-none dark:text-ink dark:placeholder:text-ink-muted/75 sm:text-base"
        />
        {query.q && (
          <button
            type="button"
            onClick={() => onUpdateFilter('q', '')}
            aria-label="清除搜尋文字"
            className="rounded-full p-1 text-ink-muted hover:bg-subtle hover:text-ink dark:text-ink-muted dark:hover:bg-subtle dark:hover:text-ink"
          >
            <X className="h-4 w-4" />
          </button>
        )}
        <kbd className="hidden rounded-theme-pill border border-hairline bg-subtle px-2 py-0.5 font-mono text-[11px] text-ink-muted dark:border-hairline dark:bg-subtle dark:text-ink-muted sm:inline-block">
          /
        </kbd>
      </div>

      {/* 快速篩選膠囊（全裝置自動折行，確保手機 / Pixel Fold / 桌面皆完整可見） */}
      <div className="flex flex-col gap-2.5 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex flex-wrap items-center gap-1.5">
          {STOCK_FILTER_OPTIONS.map((opt) => {
            const active = query.stock === opt.id;
            return (
              <button
                key={opt.id}
                type="button"
                onClick={() => onUpdateFilter('stock', opt.id as StockFilter)}
                className={`tactile-press shrink-0 rounded-theme-pill border px-3 py-1.5 text-xs font-medium transition-all ${
                  active
                    ? 'border-accent bg-accent text-white shadow-theme-btn dark:border-accent dark:bg-accent dark:text-canvas'
                    : 'border-hairline bg-surface text-ink-muted shadow-theme-btn hover:border-accent/40 hover:text-ink dark:border-hairline dark:bg-surface dark:text-ink-muted dark:hover:text-ink'
                }`}
              >
                {opt.label}
              </button>
            );
          })}

          <span className="mx-1 hidden h-4 w-px bg-hairline dark:bg-hairline sm:inline-block" />

          <button
            type="button"
            onClick={() => onUpdateFilter('is_favorite', !query.is_favorite)}
            className={`tactile-press inline-flex shrink-0 items-center gap-1 rounded-theme-pill border px-3 py-1.5 text-xs font-medium transition-all ${
              query.is_favorite
                ? 'border-gold bg-gold text-white shadow-theme-btn dark:border-gold dark:bg-gold dark:text-canvas'
                : 'border-hairline bg-subtle/80 text-ink-muted hover:border-gold/50 hover:text-gold dark:border-hairline dark:bg-subtle/80 dark:text-ink-muted dark:hover:text-gold'
            }`}
          >
            <Star className={`h-3 w-3 ${query.is_favorite ? 'fill-current' : ''}`} />
            <span>我的最愛</span>
          </button>

          {qualityFlags.map((flag) => {
            const active = Boolean(query[flag.key]);
            return (
              <button
                key={flag.key}
                type="button"
                onClick={() => onUpdateFilter(flag.key, !active)}
                className={`tactile-press shrink-0 rounded-theme-pill border px-3 py-1.5 text-xs font-medium transition-all ${
                  active
                    ? `${flag.activeTone} shadow-theme-btn`
                    : 'border-hairline bg-subtle/80 text-ink-muted hover:border-accent/40 hover:text-ink dark:border-hairline dark:bg-subtle/80 dark:text-ink-muted dark:hover:text-ink'
                }`}
              >
                {flag.label}
              </button>
            );
          })}

          <button
            type="button"
            onClick={() =>
              onUpdateFilter('code_prefix', query.code_prefix.toUpperCase() === 'FC2' ? '' : 'FC2')
            }
            className={`tactile-press shrink-0 rounded-theme-pill border px-3 py-1.5 font-mono text-xs font-medium transition-all ${
              query.code_prefix.toUpperCase() === 'FC2'
                ? 'border-accent bg-accent text-white shadow-theme-btn dark:border-accent dark:bg-accent dark:text-canvas'
                : 'border-hairline bg-subtle/80 text-ink-muted hover:border-accent/40 hover:text-ink dark:border-hairline dark:bg-subtle/80 dark:text-ink-muted dark:hover:text-ink'
            }`}
          >
            FC2
          </button>

          <button
            type="button"
            onClick={() => onUpdateFilter('is_locked', !query.is_locked)}
            title="篩選已鎖定元數據（防止自動爬蟲覆蓋）的作品"
            className={`tactile-press inline-flex shrink-0 items-center gap-1 rounded-theme-pill border px-3 py-1.5 text-xs font-medium transition-all ${
              query.is_locked
                ? 'border-stock bg-stock text-white shadow-theme-btn dark:border-stock dark:bg-stock dark:text-canvas'
                : 'border-hairline bg-subtle/80 text-ink-muted hover:border-stock/50 hover:text-stock dark:border-hairline dark:bg-subtle/80 dark:text-ink-muted dark:hover:text-stock'
            }`}
          >
            <Lock className="h-3 w-3" />
            <span>已鎖定</span>
          </button>
        </div>

        {/* 右側排序、進階篩選、版型切換 */}
        <div className="flex flex-wrap items-center justify-between gap-2 lg:shrink-0">
          <div className="flex items-center gap-1.5">
            {(() => {
              const parts = query.sort.split('_');
              const sortField = (parts[0] || 'release') as SortField;
              const sortDir: SortDirection = parts[1] === 'asc' ? 'asc' : 'desc';
              const activeMeta =
                SORT_FIELD_OPTIONS.find((o) => o.id === sortField) || SORT_FIELD_OPTIONS[0];
              const toggleDir: SortDirection = sortDir === 'desc' ? 'asc' : 'desc';
              const dirTitle =
                sortDir === 'desc'
                  ? `目前：降冪（${activeMeta.descHint}），點擊切換為升冪（${activeMeta.ascHint}）`
                  : `目前：升冪（${activeMeta.ascHint}），點擊切換為降冪（${activeMeta.descHint}）`;
              return (
                <>
                  <select
                    aria-label="排序欄位"
                    value={activeMeta.id}
                    onChange={(e) => {
                      const nextField = e.target.value as SortField;
                      const meta =
                        SORT_FIELD_OPTIONS.find((o) => o.id === nextField) ||
                        SORT_FIELD_OPTIONS[0];
                      onUpdateFilter('sort', `${meta.id}_${meta.defaultDir}` as SortOption);
                    }}
                    className="rounded-theme-pill border border-hairline bg-surface px-3 py-1.5 text-xs font-medium text-ink shadow-theme-btn focus:border-accent focus:outline-none dark:border-hairline dark:bg-surface dark:text-ink"
                  >
                    {SORT_FIELD_OPTIONS.map((opt) => (
                      <option key={opt.id} value={opt.id}>
                        {opt.label}
                      </option>
                    ))}
                  </select>

                  <button
                    type="button"
                    onClick={() =>
                      onUpdateFilter('sort', `${activeMeta.id}_${toggleDir}` as SortOption)
                    }
                    title={dirTitle}
                    aria-label={dirTitle}
                    className="tactile-press flex h-8 w-8 items-center justify-center rounded-theme-pill border border-hairline bg-surface text-ink shadow-theme-btn hover:border-accent/60 hover:text-accent dark:border-hairline dark:bg-surface dark:text-ink dark:hover:text-accent"
                  >
                    {sortDir === 'desc' ? (
                      <ArrowDownWideNarrow className="h-3.5 w-3.5" />
                    ) : (
                      <ArrowUpNarrowWide className="h-3.5 w-3.5" />
                    )}
                  </button>
                </>
              );
            })()}

            <button
              type="button"
              onClick={() => setShowAdvanced((v) => !v)}
              className={`tactile-press inline-flex items-center gap-1 rounded-theme-pill border px-3 py-1.5 text-xs font-medium shadow-theme-btn ${
                showAdvanced || query.date_from || query.date_to || query.root_code
                  ? 'border-accent/60 bg-accent-soft text-accent dark:border-accent/60 dark:bg-accent-soft dark:text-accent'
                  : 'border-hairline bg-surface text-ink-muted hover:text-ink dark:border-hairline dark:bg-surface dark:text-ink-muted'
              }`}
            >
              <SlidersHorizontal className="h-3.5 w-3.5" />
              <span>日期與儲存池</span>
            </button>

            {hasActiveFilters && (
              <button
                type="button"
                onClick={onResetFilters}
                title="重設全部篩選條件"
                className="tactile-press inline-flex items-center gap-1 rounded-theme-pill border border-hairline bg-subtle px-2.5 py-1.5 text-xs font-medium text-ink-muted hover:text-ink dark:border-hairline dark:bg-subtle dark:text-ink-muted dark:hover:text-ink"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">重設</span>
              </button>
            )}
          </div>

          {/* 顯示版型切換（網格 / 清單 / 摺疊自動雙欄） */}
          <div
            role="group"
            aria-label="顯示版型"
            className="hidden items-center rounded-theme-pill border border-hairline bg-subtle p-0.5 dark:border-hairline dark:bg-subtle sm:flex"
          >
            <button
              type="button"
              onClick={() => onChangeLayoutMode('auto')}
              title={
                isFoldableViewport
                  ? '摺疊雙欄模式（Pixel Fold 11 / 平板推薦）'
                  : '自適應模式（桌面網格／平板雙欄）'
              }
              className={`inline-flex items-center gap-1 rounded-theme-pill px-2.5 py-1 text-[11px] font-medium transition-all ${
                layoutMode === 'auto'
                  ? 'bg-surface text-ink shadow-sm dark:bg-surface dark:text-ink'
                  : 'text-ink-muted hover:text-ink dark:text-ink-muted'
              }`}
            >
              <Columns2 className="h-3.5 w-3.5" />
              <span className="hidden xl:inline">自適應</span>
            </button>
            <button
              type="button"
              onClick={() => onChangeLayoutMode('grid')}
              title="卡片網格"
              className={`rounded-theme-pill p-1.5 transition-all ${
                layoutMode === 'grid'
                  ? 'bg-surface text-ink shadow-sm dark:bg-surface dark:text-ink'
                  : 'text-ink-muted hover:text-ink dark:text-ink-muted'
              }`}
            >
              <LayoutGrid className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={() => onChangeLayoutMode('list')}
              title="清單檢視"
              className={`rounded-theme-pill p-1.5 transition-all ${
                layoutMode === 'list'
                  ? 'bg-surface text-ink shadow-sm dark:bg-surface dark:text-ink'
                  : 'text-ink-muted hover:text-ink dark:text-ink-muted'
              }`}
            >
              <List className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </div>

      {/* 目前鎖定的演員／片商／系列／番號前綴篩選標籤 */}
      {(query.actor ||
        query.maker ||
        query.series ||
        (query.code_prefix && query.code_prefix.toUpperCase() !== 'FC2')) && (
        <div className="flex flex-wrap items-center gap-2 text-xs">
          {query.actor && (
            <span className="inline-flex items-center gap-1.5 rounded-theme-pill border border-accent/40 bg-accent-soft px-3 py-1 font-medium text-accent dark:border-accent/40 dark:bg-accent-soft dark:text-accent">
              <User className="h-3.5 w-3.5" />
              <span>演員：{query.actor}</span>
              <button
                type="button"
                onClick={() => onUpdateFilter('actor', '')}
                aria-label="移除演員篩選"
                className="rounded-full p-0.5 hover:bg-accent/20"
              >
                <X className="h-3 w-3" />
              </button>
            </span>
          )}
          {query.maker && (
            <span className="inline-flex items-center gap-1.5 rounded-theme-pill border border-accent/40 bg-accent-soft px-3 py-1 font-medium text-accent dark:border-accent/40 dark:bg-accent-soft dark:text-accent">
              <Building2 className="h-3.5 w-3.5" />
              <span>片商：{query.maker}</span>
              <button
                type="button"
                onClick={() => onUpdateFilter('maker', '')}
                aria-label="移除片商篩選"
                className="rounded-full p-0.5 hover:bg-accent/20"
              >
                <X className="h-3 w-3" />
              </button>
            </span>
          )}
          {query.series && (
            <span className="inline-flex items-center gap-1.5 rounded-theme-pill border border-accent/40 bg-accent-soft px-3 py-1 font-medium text-accent dark:border-accent/40 dark:bg-accent-soft dark:text-accent">
              <Layers className="h-3.5 w-3.5" />
              <span>系列：{formatSeriesBilingual(query.series, seriesZh)}</span>
              <button
                type="button"
                onClick={() => onUpdateFilter('series', '')}
                aria-label="移除系列篩選"
                className="rounded-full p-0.5 hover:bg-accent/20"
              >
                <X className="h-3 w-3" />
              </button>
            </span>
          )}
          {query.code_prefix && query.code_prefix.toUpperCase() !== 'FC2' && (
            <span className="inline-flex items-center gap-1.5 rounded-theme-pill border border-accent/40 bg-accent-soft px-3 py-1 font-mono font-medium text-accent dark:border-accent/40 dark:bg-accent-soft dark:text-accent">
              <Tag className="h-3.5 w-3.5" />
              <span>前綴：{query.code_prefix}</span>
              <button
                type="button"
                onClick={() => onUpdateFilter('code_prefix', '')}
                aria-label="移除番號前綴篩選"
                className="rounded-full p-0.5 hover:bg-accent/20"
              >
                <X className="h-3 w-3" />
              </button>
            </span>
          )}
        </div>
      )}

      {/* 展開式進階日期與儲存池條件 */}
      {showAdvanced && (
        <div className="grid grid-cols-1 gap-3 rounded-theme-card border border-hairline bg-surface p-4 shadow-theme-card dark:border-hairline dark:bg-surface sm:grid-cols-3">
          <label className="flex flex-col gap-1 text-xs text-ink-muted dark:text-ink-muted">
            <span className="inline-flex items-center gap-1 font-medium">
              <Calendar className="h-3.5 w-3.5" />
              發行日（起）
            </span>
            <input
              type="date"
              value={query.date_from}
              onChange={(e) => onUpdateFilter('date_from', e.target.value)}
              className="rounded-theme-input border border-hairline bg-subtle px-3 py-1.5 font-mono text-xs text-ink focus:border-accent focus:outline-none dark:border-hairline dark:bg-subtle dark:text-ink"
            />
          </label>
          <label className="flex flex-col gap-1 text-xs text-ink-muted dark:text-ink-muted">
            <span className="inline-flex items-center gap-1 font-medium">
              <Calendar className="h-3.5 w-3.5" />
              發行日（迄）
            </span>
            <input
              type="date"
              value={query.date_to}
              onChange={(e) => onUpdateFilter('date_to', e.target.value)}
              className="rounded-theme-input border border-hairline bg-subtle px-3 py-1.5 font-mono text-xs text-ink focus:border-accent focus:outline-none dark:border-hairline dark:bg-subtle dark:text-ink"
            />
          </label>
          <label className="flex flex-col gap-1 text-xs text-ink-muted dark:text-ink-muted">
            <span className="font-medium">指定儲存池（Root Code）</span>
            <select
              value={query.root_code}
              onChange={(e) => onUpdateFilter('root_code', e.target.value)}
              className="rounded-theme-input border border-hairline bg-subtle px-3 py-1.5 font-mono text-xs text-ink focus:border-accent focus:outline-none dark:border-hairline dark:bg-subtle dark:text-ink"
            >
              <option value="">全部儲存池</option>
              {availableRoots.map((r) => (
                <option key={r.root_code} value={r.root_code}>
                  {r.root_code} · {r.display_name}
                </option>
              ))}
            </select>
          </label>
        </div>
      )}
    </section>
  );
};

export default SearchFilterBar;
