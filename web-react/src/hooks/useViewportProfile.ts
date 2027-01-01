import { useEffect, useState } from 'react';
import type { ViewportProfile } from '../types/eva';

function detectProfile(width: number): ViewportProfile {
  if (width < 720) return 'mobile';
  if (width < 1180) return 'foldable';
  return 'desktop';
}

/**
 * 依據視窗寬度精準區分三種裝置形態：
 * - mobile (< 720px)：手機與 Pixel Fold 11 摺疊封面屏
 * - foldable (720px ~ 1179px)：平板與 Pixel Fold 11 展開內屏（啟用雙欄主從檢視）
 * - desktop (>= 1180px)：電腦桌面瀏覽器居中寬幅舞台
 */
export function useViewportProfile(): ViewportProfile {
  const [profile, setProfile] = useState<ViewportProfile>(() =>
    typeof window !== 'undefined' ? detectProfile(window.innerWidth) : 'desktop'
  );

  useEffect(() => {
    const onResize = () => {
      setProfile(detectProfile(window.innerWidth));
    };
    window.addEventListener('resize', onResize, { passive: true });
    return () => window.removeEventListener('resize', onResize);
  }, []);

  return profile;
}
