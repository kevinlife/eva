import { useCallback, useEffect, useState } from 'react';
import type { ColorMode, LayoutMode, PathMode } from '../types/eva';

const STORAGE_KEYS = {
  colorMode: 'eva.theme',
  pathMode: 'eva.pathMode',
  layoutMode: 'eva.layout',
} as const;

function readStored<T extends string>(key: string, allowed: readonly T[], fallback: T): T {
  try {
    const val = window.localStorage.getItem(key);
    if (val && (allowed as readonly string[]).includes(val)) {
      return val as T;
    }
  } catch {
    // 無痕模式或禁用 localStorage 時使用預設值
  }
  return fallback;
}

export interface ThemePrefsState {
  readonly colorMode: ColorMode;
  readonly pathMode: PathMode;
  readonly layoutMode: LayoutMode;
  readonly setColorMode: (mode: ColorMode) => void;
  readonly toggleColorMode: () => void;
  readonly setPathMode: (mode: PathMode) => void;
  readonly setLayoutMode: (mode: LayoutMode) => void;
}

export function useThemePrefs(): ThemePrefsState {
  const [colorMode, setColorModeState] = useState<ColorMode>(() =>
    readStored(STORAGE_KEYS.colorMode, ['light', 'dark'] as const, 'light')
  );
  const [pathMode, setPathModeState] = useState<PathMode>(() =>
    readStored(STORAGE_KEYS.pathMode, ['smb_unc', 'linux', 'macos_smb'] as const, 'smb_unc')
  );
  const [layoutMode, setLayoutModeState] = useState<LayoutMode>(() =>
    readStored(STORAGE_KEYS.layoutMode, ['auto', 'grid', 'list'] as const, 'auto')
  );

  useEffect(() => {
    const root = document.documentElement;
    root.removeAttribute('data-style');
    root.classList.toggle('dark', colorMode === 'dark');

    const metaTheme = document.querySelector('meta[name="theme-color"]');
    if (metaTheme) {
      metaTheme.setAttribute('content', colorMode === 'dark' ? '#0D111A' : '#F6F4EF');
    }
    try {
      window.localStorage.setItem(STORAGE_KEYS.colorMode, colorMode);
    } catch {
      // 略過儲存例外
    }
  }, [colorMode]);

  const setColorMode = useCallback((mode: ColorMode) => {
    setColorModeState(mode);
  }, []);

  const toggleColorMode = useCallback(() => {
    setColorModeState((prev) => (prev === 'light' ? 'dark' : 'light'));
  }, []);

  const setPathMode = useCallback((mode: PathMode) => {
    setPathModeState(mode);
    try {
      window.localStorage.setItem(STORAGE_KEYS.pathMode, mode);
    } catch {
      // 略過儲存例外
    }
  }, []);

  const setLayoutMode = useCallback((mode: LayoutMode) => {
    setLayoutModeState(mode);
    try {
      window.localStorage.setItem(STORAGE_KEYS.layoutMode, mode);
    } catch {
      // 略過儲存例外
    }
  }, []);

  return {
    colorMode,
    pathMode,
    layoutMode,
    setColorMode,
    toggleColorMode,
    setPathMode,
    setLayoutMode,
  };
}
