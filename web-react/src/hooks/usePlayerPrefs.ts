import { useCallback, useState } from 'react';
import type { PlayerEngine } from '../types/eva';

const STORAGE_KEY = 'eva_player_engine';

function loadInitialEngine(): PlayerEngine {
  if (typeof window === 'undefined') return 'xgplayer';
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (saved === 'native' || saved === 'xgplayer') {
      return saved;
    }
  } catch {
    // 忽略隱私模式或儲存存取限制
  }
  return 'xgplayer';
}

export function usePlayerPrefs() {
  const [playerEngine, setPlayerEngineState] = useState<PlayerEngine>(loadInitialEngine);

  const setPlayerEngine = useCallback((engine: PlayerEngine) => {
    setPlayerEngineState(engine);
    try {
      window.localStorage.setItem(STORAGE_KEY, engine);
    } catch {
      // 忽略儲存寫入失敗
    }
  }, []);

  return { playerEngine, setPlayerEngine };
}
