import { useCallback, useEffect, useState } from 'react';
import type { ColorMode, LayoutMode, PathMode, VisualStyle } from '../types/eva';

const STORAGE_KEYS = {
  style: 'rhapsody.visualStyle',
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
  readonly visualStyle: VisualStyle;
  readonly colorMode: ColorMode;
  readonly pathMode: PathMode;
  readonly layoutMode: LayoutMode;
  readonly setVisualStyle: (style: VisualStyle) => void;
  readonly toggleVisualStyle: () => void;
  readonly setColorMode: (mode: ColorMode) => void;
  readonly toggleColorMode: () => void;
  readonly setPathMode: (mode: PathMode) => void;
  readonly setLayoutMode: (mode: LayoutMode) => void;
}

export function useThemePrefs(): ThemePrefsState {
  const [visualStyle, setVisualStyleState] = useState<VisualStyle>(() =>
    readStored(STORAGE_KEYS.style, ['healing', 'velvet'] as const, 'healing')
  );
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
    root.setAttribute('data-style', visualStyle);
    root.classList.toggle('dark', colorMode === 'dark');

    const metaTheme = document.querySelector('meta[name="theme-color"]');
    if (metaTheme) {
      const bgHex =
        visualStyle === 'healing'
          ? colorMode === 'dark'
            ? '#0D111A'
            : '#F6F4EF'
          : colorMode === 'dark'
            ? '#100E12'
            : '#FAF6F0';
      metaTheme.setAttribute('content', bgHex);
    }
    try {
      window.localStorage.setItem(STORAGE_KEYS.style, visualStyle);
      window.localStorage.setItem(STORAGE_KEYS.colorMode, colorMode);
    } catch {
      // 略過儲存例外
    }
  }, [visualStyle, colorMode]);

  const setVisualStyle = useCallback((style: VisualStyle) => {
    setVisualStyleState(style);
  }, []);

  const toggleVisualStyle = useCallback(() => {
    setVisualStyleState((prev) => (prev === 'healing' ? 'velvet' : 'healing'));
  }, []);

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
    visualStyle,
    colorMode,
    pathMode,
    layoutMode,
    setVisualStyle,
    toggleVisualStyle,
    setColorMode,
    toggleColorMode,
    setPathMode,
    setLayoutMode,
  };
}
