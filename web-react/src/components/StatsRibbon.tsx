import React from 'react';
import { Clapperboard, HardDrive, History, Magnet } from 'lucide-react';
import { formatBytes, formatNumber } from '../data/mockData';
import type { OverviewStatsResponse } from '../types/eva';

export interface StatsRibbonProps {
  readonly overview: OverviewStatsResponse | null;
  readonly compact?: boolean;
  readonly onQuickFilterStock?: () => void;
  readonly onQuickFilterMagnet?: () => void;
}

export const StatsRibbon: React.FC<StatsRibbonProps> = ({
  overview,
  compact = false,
  onQuickFilterStock,
  onQuickFilterMagnet,
}) => {
  if (!overview) {
    return (
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {[1, 2, 3, 4].map((idx) => (
          <div
            key={idx}
            className="h-20 animate-pulse rounded-theme-card border border-hairline bg-surface/70 dark:border-hairline dark:bg-surface/70"
          />
        ))}
      </div>
    );
  }

  const { counts } = overview;

  if (compact) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-theme-card border border-hairline bg-surface px-4 py-2.5 text-xs shadow-theme-card dark:border-hairline dark:bg-surface">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 font-mono tabular-nums">
          <span className="inline-flex items-center gap-1.5 text-ink dark:text-ink">
            <span className="h-2 w-2 rounded-full bg-stock dark:bg-stock" />
            {formatNumber(counts.total_videos)} 作品
          </span>
          <span className="text-stock dark:text-stock">
            {formatNumber(counts.nas_video_files)} 庫存
          </span>
          <span className="text-magnet dark:text-magnet">
            {formatNumber(counts.total_magnets)} 磁力
          </span>
          <span className="text-ltx dark:text-ltx">
            {formatNumber(counts.ltx_magnets)} _LTX
          </span>
        </div>
        <span className="font-mono text-[11px] text-ink-muted dark:text-ink-muted">
          {formatBytes(counts.nas_total_bytes)}
        </span>
      </div>
    );
  }

  const cards = [
    {
      label: '總典藏作品',
      value: formatNumber(counts.total_videos),
      sub: `涵蓋 ${formatNumber(counts.total_actors)} 位演員`,
      icon: <Clapperboard className="h-4 w-4 text-accent dark:text-accent" />,
      badgeClass: 'bg-accent-soft text-accent dark:bg-accent-soft dark:text-accent',
      onClick: undefined,
    },
    {
      label: 'NAS 在庫影片',
      value: formatNumber(counts.nas_video_files),
      sub: `${formatNumber(counts.in_stock_videos)} 部作品 · ${formatBytes(counts.nas_total_bytes)}`,
      icon: <HardDrive className="h-4 w-4 text-stock dark:text-stock" />,
      badgeClass: 'bg-stock-soft text-stock dark:bg-stock-soft dark:text-stock',
      onClick: onQuickFilterStock,
    },
    {
      label: '精選磁力連結',
      value: formatNumber(counts.total_magnets),
      sub: `${formatNumber(counts.with_magnet_videos)} 部含磁力 · ${formatNumber(counts.ltx_magnets)} 條 _LTX`,
      icon: <Magnet className="h-4 w-4 text-magnet dark:text-magnet" />,
      badgeClass: 'bg-magnet-soft text-magnet dark:bg-magnet-soft dark:text-magnet',
      onClick: onQuickFilterMagnet,
    },
    {
      label: '追蹤實體位置',
      value: formatNumber(counts.total_locations),
      sub: `${formatNumber(counts.total_transitions)} 筆搬移時間軸紀錄`,
      icon: <History className="h-4 w-4 text-ltx dark:text-ltx" />,
      badgeClass: 'bg-ltx-soft text-ltx dark:bg-ltx-soft dark:text-ltx',
      onClick: undefined,
    },
  ] as const;

  return (
    <section
      aria-label="典藏系統概況"
      className="grid grid-cols-2 gap-3 lg:grid-cols-4"
    >
      {cards.map((card) => {
        const clickable = Boolean(card.onClick);
        return (
          <div
            key={card.label}
            role={clickable ? 'button' : undefined}
            tabIndex={clickable ? 0 : undefined}
            onClick={card.onClick}
            onKeyDown={(e) => {
              if (clickable && (e.key === 'Enter' || e.key === ' ')) {
                e.preventDefault();
                card.onClick?.();
              }
            }}
            className={`velvet-card-hover flex items-start justify-between gap-2 rounded-theme-card border border-hairline bg-surface p-4 shadow-theme-card transition-all dark:border-hairline dark:bg-surface ${
              clickable ? 'tactile-press cursor-pointer hover:border-accent/40' : ''
            }`}
          >
            <div className="min-w-0">
              <div className="text-xs font-medium text-ink-muted dark:text-ink-muted">
                {card.label}
              </div>
              <div className="mt-1 font-mono text-xl font-semibold tabular-nums text-ink dark:text-ink sm:text-2xl">
                {card.value}
              </div>
              <div className="mt-1 truncate text-[11px] text-ink-muted dark:text-ink-muted">
                {card.sub}
              </div>
            </div>
            <div
              className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-theme-pill ${card.badgeClass}`}
            >
              {card.icon}
            </div>
          </div>
        );
      })}
    </section>
  );
};

export default StatsRibbon;
