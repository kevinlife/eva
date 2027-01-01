import React from 'react';
import { Lock } from 'lucide-react';

export interface VideoBadgesProps {
  readonly hasNasStock: boolean;
  readonly hasMagnet: boolean;
  readonly isLtx: boolean;
  readonly is4k: boolean;
  readonly isChSub: boolean;
  readonly isUncensored: boolean;
  readonly isLocked?: boolean;
  readonly magnetCount?: number;
  readonly compact?: boolean;
}

export const VideoBadges: React.FC<VideoBadgesProps> = ({
  hasNasStock,
  hasMagnet,
  isLtx,
  is4k,
  isChSub,
  isUncensored,
  isLocked = false,
  magnetCount = 0,
  compact = false,
}) => {
  const pad = compact ? 'px-1.5 py-0.5 text-[10px]' : 'px-2 py-0.5 text-[11px]';

  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {hasNasStock ? (
        <span
          className={`inline-flex items-center gap-1 rounded-theme-pill border border-stock/25 bg-stock-soft font-medium text-stock dark:border-stock/30 dark:bg-stock-soft dark:text-stock ${pad}`}
        >
          <span className="h-1.5 w-1.5 rounded-full bg-stock dark:bg-stock" />
          NAS 在庫
        </span>
      ) : hasMagnet ? (
        <span
          className={`inline-flex items-center rounded-theme-pill border border-magnet/25 bg-magnet-soft font-medium text-magnet dark:border-magnet/30 dark:bg-magnet-soft dark:text-magnet ${pad}`}
        >
          僅磁力{magnetCount > 0 ? ` · ${magnetCount}` : ''}
        </span>
      ) : (
        <span
          className={`inline-flex items-center rounded-theme-pill border border-hairline bg-subtle font-medium text-ink-muted dark:border-hairline dark:bg-subtle dark:text-ink-muted ${pad}`}
        >
          無庫存
        </span>
      )}

      {/* _LTX 清晰無碼流出權重最高，優先於一般無碼與 4K */}
      {isLtx && (
        <span
          className={`inline-flex items-center rounded-theme-pill border border-ltx/35 bg-ltx-soft font-mono font-semibold text-ltx dark:border-ltx/40 dark:bg-ltx-soft dark:text-ltx ${pad}`}
        >
          _LTX 清晰無碼
        </span>
      )}

      {!isLtx && isUncensored && (
        <span
          className={`inline-flex items-center rounded-theme-pill border border-ltx/25 bg-ltx-soft font-medium text-ltx dark:border-ltx/30 dark:bg-ltx-soft dark:text-ltx ${pad}`}
        >
          無碼
        </span>
      )}

      {is4k && (
        <span
          className={`inline-flex items-center rounded-theme-pill border border-accent/25 bg-accent-soft font-mono font-semibold text-accent dark:border-accent/30 dark:bg-accent-soft dark:text-accent ${pad}`}
        >
          4K
        </span>
      )}

      {isChSub && (
        <span
          className={`inline-flex items-center rounded-theme-pill border border-gold/30 bg-gold-soft font-medium text-gold dark:border-gold/30 dark:bg-gold-soft dark:text-gold ${pad}`}
        >
          中字 _C
        </span>
      )}

      {isLocked && (
        <span
          title="已鎖定人工元數據"
          className={`inline-flex items-center gap-0.5 rounded-theme-pill border border-hairline bg-subtle text-ink-muted dark:border-hairline dark:bg-subtle dark:text-ink-muted ${pad}`}
        >
          <Lock className="h-2.5 w-2.5" />
          已鎖定
        </span>
      )}
    </div>
  );
};

export default VideoBadges;
