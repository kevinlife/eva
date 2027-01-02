import React, { useEffect, useState } from 'react';
import { Film } from 'lucide-react';
import { buildThumbUrl } from '../api/client';

export interface CoverImageProps {
  readonly coverFileId: number | null;
  readonly coverVer?: string | null;
  readonly webCoverUrl?: string | null;
  readonly canonicalCode: string | null;
  readonly subtitle?: string | null;
  readonly width?: number;
  readonly alt: string;
  readonly className?: string;
}

/**
 * 封面圖層（優先讀取本機 EVA_COVERS 代理縮圖；無圖或載入失敗時無縫降級為精裝排版卡片）。
 */
export const CoverImage: React.FC<CoverImageProps> = ({
  coverFileId,
  coverVer,
  webCoverUrl,
  canonicalCode,
  subtitle,
  width = 480,
  alt,
  className = '',
}) => {
  const primarySrc = coverFileId ? buildThumbUrl(coverFileId, width, coverVer) : webCoverUrl || '';
  const [failed, setFailed] = useState(!primarySrc);

  useEffect(() => {
    setFailed(!primarySrc);
  }, [primarySrc]);

  if (!primarySrc || failed) {
    return (
      <div
        className={`flex flex-col items-center justify-center bg-gradient-to-br from-subtle via-surface to-accent-soft/60 p-3 text-center dark:from-subtle dark:via-surface dark:to-accent-soft/40 ${className}`}
      >
        <Film className="mb-1.5 h-5 w-5 text-ink-muted/60 dark:text-ink-muted/60" />
        <div className="max-w-full truncate font-mono text-xs font-semibold tracking-wider text-ink dark:text-ink">
          {canonicalCode || 'UNIDENTIFIED'}
        </div>
        {subtitle && (
          <div className="mt-0.5 max-w-full truncate font-mono text-[10px] text-ink-muted dark:text-ink-muted">
            {subtitle}
          </div>
        )}
      </div>
    );
  }

  return (
    <img
      src={primarySrc}
      alt={alt}
      loading="lazy"
      decoding="async"
      onError={() => setFailed(true)}
      className={`object-cover object-top transition-transform duration-500 ${className}`}
    />
  );
};

export default CoverImage;
