import { useCallback, useEffect, useRef, useState } from 'react';
import { searchVideos } from '../api/client';
import type { SearchQueryParams, SearchResponse } from '../types/eva';

export const DEFAULT_SEARCH_QUERY: SearchQueryParams = {
  q: '',
  date_from: '',
  date_to: '',
  stock: 'review',
  root_code: '',
  is_ch_sub: false,
  is_4k: false,
  is_uncensored: false,
  is_ltx: false,
  multi_file: false,
  code_only: false,
  has_cover: false,
  is_favorite: false,
  is_locked: false,
  code_prefix: '',
  actor: '',
  maker: '',
  series: '',
  sort: 'release_desc',
  page: 1,
  page_size: 24,
};

export function useVideoSearch(initialActor = '') {
  const [query, setQuery] = useState<SearchQueryParams>(() => ({
    ...DEFAULT_SEARCH_QUERY,
    actor: initialActor,
  }));
  const [debouncedQ, setDebouncedQ] = useState(query.q);
  const [result, setResult] = useState<SearchResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);
  const reqIdRef = useRef(0);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedQ(query.q);
    }, 220);
    return () => window.clearTimeout(timer);
  }, [query.q]);

  useEffect(() => {
    const myId = ++reqIdRef.current;
    setLoading(true);
    setError(null);
    searchVideos({ ...query, q: debouncedQ })
      .then((res) => {
        if (myId !== reqIdRef.current) return;
        setResult(res);
      })
      .catch((err: unknown) => {
        if (myId !== reqIdRef.current) return;
        setError(err instanceof Error ? err.message : '查詢失敗');
      })
      .finally(() => {
        if (myId === reqIdRef.current) {
          setLoading(false);
        }
      });
  }, [
    debouncedQ,
    query.date_from,
    query.date_to,
    query.stock,
    query.root_code,
    query.is_ch_sub,
    query.is_4k,
    query.is_uncensored,
    query.is_ltx,
    query.multi_file,
    query.code_only,
    query.has_cover,
    query.is_favorite,
    query.is_locked,
    query.code_prefix,
    query.actor,
    query.maker,
    query.series,
    query.sort,
    query.page,
    query.page_size,
    refreshTick,
  ]);

  const updateFilter = useCallback(
    <K extends keyof SearchQueryParams>(key: K, value: SearchQueryParams[K]) => {
      setQuery((prev) => {
        const autoAllStock =
          (key === 'is_favorite' || key === 'is_locked') &&
          value === true &&
          prev.stock === 'review';
        return {
          ...prev,
          ...(autoAllStock ? { stock: 'all' as const } : {}),
          [key]: value,
          page: key === 'page' ? (value as number) : 1,
        };
      });
    },
    []
  );

  const applyFacetFilter = useCallback(
    (facet: {
      readonly actor?: string;
      readonly maker?: string;
      readonly series?: string;
      readonly code_prefix?: string;
    }) => {
      setQuery((prev) => ({
        ...prev,
        q: '',
        stock: 'all',
        actor: facet.actor ?? '',
        maker: facet.maker ?? '',
        series: facet.series ?? '',
        code_prefix: facet.code_prefix ?? '',
        page: 1,
      }));
      setDebouncedQ('');
    },
    []
  );

  const resetFilters = useCallback(() => {
    setQuery(DEFAULT_SEARCH_QUERY);
    setDebouncedQ('');
  }, []);

  const refresh = useCallback(() => {
    setRefreshTick((t) => t + 1);
  }, []);

  const patchItemFavorite = useCallback((videoId: number, isFavorite: boolean) => {
    setResult((prev) => {
      if (!prev) return prev;
      let changed = false;
      const nextItems = prev.items.map((item) => {
        if (item.video_id !== videoId) return item;
        changed = true;
        return { ...item, is_favorite: isFavorite };
      });
      return changed ? { ...prev, items: nextItems } : prev;
    });
  }, []);

  return {
    query,
    result,
    loading,
    error,
    updateFilter,
    applyFacetFilter,
    resetFilters,
    refresh,
    patchItemFavorite,
  };
}
