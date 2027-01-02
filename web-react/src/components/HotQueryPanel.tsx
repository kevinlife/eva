import React, { useEffect, useState } from 'react';
import {
  Building2,
  Flame,
  Layers,
  Loader2,
  Search,
  Tag,
  Users,
  X,
} from 'lucide-react';
import { fetchHotFacets } from '../api/client';
import { formatNumber, formatSeriesBilingual } from '../data/mockData';
import type { HotFacetItem, HotFacetsResponse } from '../types/eva';

export type HotFacetType = 'actor' | 'maker' | 'series' | 'code_prefix';

export interface HotQueryPanelProps {
  readonly onSelectFacet: (type: HotFacetType, value: string) => void;
}

const LIMIT_OPTIONS: readonly number[] = [30, 60, 100];

export const HotQueryPanel: React.FC<HotQueryPanelProps> = ({ onSelectFacet }) => {
  const [query, setQuery] = useState('');
  const [debouncedQuery, setDebouncedQuery] = useState('');
  const [limit, setLimit] = useState(60);
  const [data, setData] = useState<HotFacetsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedQuery(query.trim());
    }, 220);
    return () => window.clearTimeout(timer);
  }, [query]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchHotFacets(debouncedQuery, limit)
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : '載入熱門查詢失敗');
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [debouncedQuery, limit]);

  const sections: readonly {
    readonly key: HotFacetType;
    readonly title: string;
    readonly icon: React.ReactNode;
    readonly items: readonly HotFacetItem[];
    readonly emptyText: string;
    readonly mono?: boolean;
  }[] = [
    {
      key: 'actor',
      title: '熱門演員',
      icon: <Users className="h-4 w-4 text-accent dark:text-accent" />,
      items: data?.actors ?? [],
      emptyText: debouncedQuery
        ? `找不到名稱包含「${debouncedQuery}」的演員。`
        : '目前尚無演員資料。',
    },
    {
      key: 'maker',
      title: '熱門片商（Maker）',
      icon: <Building2 className="h-4 w-4 text-accent dark:text-accent" />,
      items: data?.makers ?? [],
      emptyText: debouncedQuery
        ? `找不到名稱包含「${debouncedQuery}」的片商。`
        : '目前尚無片商資料。',
    },
    {
      key: 'series',
      title: '熱門系列（Series）',
      icon: <Layers className="h-4 w-4 text-accent dark:text-accent" />,
      items: data?.series ?? [],
      emptyText: debouncedQuery
        ? `找不到名稱包含「${debouncedQuery}」的系列。`
        : '目前尚無系列資料，可透過「資料補齊」或「線上查詢」補完後自動統計。',
    },
    {
      key: 'code_prefix',
      title: '熱門番號前綴（Prefix）',
      icon: <Tag className="h-4 w-4 text-accent dark:text-accent" />,
      items: data?.prefixes ?? [],
      emptyText: debouncedQuery
        ? `找不到包含「${debouncedQuery}」的番號前綴。`
        : '目前尚無番號前綴資料。',
      mono: true,
    },
  ];

  return (
    <div className="space-y-5">
      {/* 篩選與數量控制列 */}
      <section className="rounded-theme-card border border-hairline bg-surface p-5 shadow-theme-card dark:border-hairline dark:bg-surface">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="inline-flex items-center gap-2 font-display text-lg font-bold text-ink dark:text-ink sm:text-xl">
              <Flame className="h-5 w-5 text-accent dark:text-accent" />
              <span>熱門查詢（點擊立即檢索）</span>
            </h1>
            <p className="mt-1 text-xs text-ink-muted dark:text-ink-muted">
              依典藏作品數排序，涵蓋演員、片商、系列與番號前綴；點擊任一膠囊將切換至「全部作品」、清除既有搜尋關鍵字並精準篩選。
            </p>
          </div>

          <div
            role="group"
            aria-label="顯示數量上限"
            className="flex items-center gap-1 rounded-theme-pill border border-hairline bg-subtle p-1 dark:border-hairline dark:bg-subtle"
          >
            {LIMIT_OPTIONS.map((opt) => {
              const active = limit === opt;
              return (
                <button
                  key={opt}
                  type="button"
                  onClick={() => setLimit(opt)}
                  className={`tactile-press rounded-theme-pill px-3 py-1 font-mono text-[11px] font-semibold transition-all ${
                    active
                      ? 'bg-accent text-white shadow-theme-btn dark:bg-accent dark:text-canvas'
                      : 'text-ink-muted hover:text-ink dark:text-ink-muted dark:hover:text-ink'
                  }`}
                >
                  Top {opt}
                </button>
              );
            })}
          </div>
        </div>

        <div className="relative mt-4">
          <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-muted dark:text-ink-muted" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="輸入關鍵字篩選演員、片商、系列（支援中文）或番號前綴…"
            aria-label="篩選熱門查詢項目"
            className="w-full rounded-theme-input border border-hairline bg-subtle/60 py-2 pl-10 pr-9 text-xs text-ink placeholder:text-ink-muted/75 focus:border-accent focus:outline-none dark:border-hairline dark:bg-subtle/60 dark:text-ink sm:text-sm"
          />
          {query && (
            <button
              type="button"
              onClick={() => setQuery('')}
              aria-label="清除篩選關鍵字"
              className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-full p-1 text-ink-muted hover:bg-surface hover:text-ink dark:text-ink-muted dark:hover:bg-surface"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>

        {error && (
          <div className="mt-3 rounded-theme-input border border-danger/40 bg-danger-soft px-3.5 py-2.5 text-xs text-danger dark:border-danger/40 dark:bg-danger-soft dark:text-danger">
            {error}
          </div>
        )}
      </section>

      {/* 四大熱門維度膠囊卡片 */}
      {sections.map((sec) => (
        <section
          key={sec.key}
          className="rounded-theme-card border border-hairline bg-surface p-5 shadow-theme-card dark:border-hairline dark:bg-surface"
        >
          <div className="flex items-center justify-between gap-2">
            <h2 className="inline-flex items-center gap-2 font-display text-base font-bold text-ink dark:text-ink">
              {sec.icon}
              <span>{sec.title}</span>
            </h2>
            <span className="font-mono text-[11px] text-ink-muted dark:text-ink-muted">
              {loading ? (
                <span className="inline-flex items-center gap-1">
                  <Loader2 className="h-3 w-3 animate-spin" />
                  載入中…
                </span>
              ) : (
                `${formatNumber(sec.items.length)} 項`
              )}
            </span>
          </div>

          {sec.items.length > 0 ? (
            <div className="mt-3 flex flex-wrap gap-2">
              {sec.items.map((item) => {
                const displayText =
                  sec.key === 'series'
                    ? formatSeriesBilingual(item.label, item.label_zh)
                    : item.label;
                return (
                  <button
                    key={`${sec.key}-${item.label}`}
                    type="button"
                    title={displayText}
                    onClick={() => onSelectFacet(sec.key, item.label)}
                    className="tactile-press inline-flex max-w-full items-center gap-1.5 rounded-theme-pill border border-hairline bg-subtle px-3 py-1.5 text-xs font-medium text-ink shadow-theme-btn hover:border-accent hover:text-accent dark:border-hairline dark:bg-subtle dark:text-ink dark:hover:text-accent"
                  >
                    <span
                      className={`truncate ${sec.mono ? 'font-mono font-semibold' : ''}`}
                    >
                      {displayText}
                    </span>
                    <span className="shrink-0 font-mono text-[10px] text-ink-muted dark:text-ink-muted">
                      {formatNumber(item.video_count)}
                    </span>
                  </button>
                );
              })}
            </div>
          ) : (
            !loading && (
              <div className="mt-3 rounded-theme-input border border-dashed border-hairline bg-subtle/35 px-4 py-5 text-center text-xs text-ink-muted dark:border-hairline dark:bg-subtle/35 dark:text-ink-muted">
                {sec.emptyText}
              </div>
            )
          )}
        </section>
      ))}
    </div>
  );
};

export default HotQueryPanel;
