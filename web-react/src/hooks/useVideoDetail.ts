import { useCallback, useEffect, useState } from 'react';
import { fetchVideoDetail, patchVideo } from '../api/client';
import type { VideoDetailResponse, VideoPatchPayload } from '../types/eva';

function parseHashVideoId(): number | null {
  if (typeof window === 'undefined') return null;
  const m = window.location.hash.match(/^#video=(\d+)$/);
  return m ? Number(m[1]) : null;
}

export function useVideoDetail() {
  const [selectedId, setSelectedId] = useState<number | null>(() => parseHashVideoId());
  const [detail, setDetail] = useState<VideoDetailResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const openVideo = useCallback((videoId: number) => {
    setSelectedId(videoId);
    const nextHash = `#video=${videoId}`;
    if (window.location.hash !== nextHash) {
      window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}${nextHash}`);
    }
  }, []);

  const closeVideo = useCallback(() => {
    setSelectedId(null);
    setDetail(null);
    if (window.location.hash.startsWith('#video=')) {
      window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}`);
    }
  }, []);

  useEffect(() => {
    const onHashChange = () => {
      setSelectedId(parseHashVideoId());
    };
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

  useEffect(() => {
    if (selectedId === null) {
      setDetail(null);
      setError(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchVideoDetail(selectedId)
      .then((res) => {
        if (!cancelled) setDetail(res);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : '載入作品詳情失敗');
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedId]);

  const saveMetadata = useCallback(
    async (payload: VideoPatchPayload): Promise<VideoDetailResponse | null> => {
      if (selectedId === null) return null;
      setSaving(true);
      try {
        const updated = await patchVideo(selectedId, payload);
        setDetail(updated);
        return updated;
      } finally {
        setSaving(false);
      }
    },
    [selectedId]
  );

  const reloadDetail = useCallback(
    (silent = false) => {
      if (selectedId === null) return;
      if (!silent) setLoading(true);
      fetchVideoDetail(selectedId)
        .then((res) => setDetail(res))
        .catch(() => {})
        .finally(() => {
          if (!silent) setLoading(false);
        });
    },
    [selectedId]
  );

  const patchDetailFavorite = useCallback(
    (videoId: number, isFavorite: boolean, favoritedAt?: string | null) => {
      setDetail((prev) => {
        if (!prev || prev.video.video_id !== videoId) return prev;
        return {
          ...prev,
          video: {
            ...prev.video,
            is_favorite: isFavorite,
            favorited_at:
              favoritedAt !== undefined
                ? favoritedAt
                : isFavorite
                  ? prev.video.favorited_at ?? null
                  : null,
          },
        };
      });
    },
    []
  );

  return {
    selectedId,
    detail,
    loading,
    saving,
    error,
    openVideo,
    closeVideo,
    saveMetadata,
    reloadDetail,
    patchDetailFavorite,
  };
}
