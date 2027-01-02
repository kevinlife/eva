import React, { useCallback, useEffect, useRef, useState } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
import { fetchHealth, fetchOverviewStats, setVideoFavorite } from './api/client';
import AmbientOrb from './components/AmbientOrb';
import DetailDrawer from './components/DetailDrawer';
import IntakeModal from './components/IntakeModal';
import MobileBottomDock from './components/MobileBottomDock';
import ToastHost from './components/ToastHost';
import TopNavBar from './components/TopNavBar';
import VideoPlayerModal from './components/VideoPlayerModal';
import { usePlayerPrefs } from './hooks/usePlayerPrefs';
import { useThemePrefs } from './hooks/useThemePrefs';
import { useToast } from './hooks/useToast';
import { useVideoDetail } from './hooks/useVideoDetail';
import { useVideoSearch } from './hooks/useVideoSearch';
import { useViewportProfile } from './hooks/useViewportProfile';
import CatalogPage from './pages/CatalogPage';
import SystemOpsPage from './pages/SystemOpsPage';
import type { OverviewStatsResponse, PlayMediaTarget, VideoPatchPayload } from './types/eva';

export interface AppShellProps {
  readonly className?: string;
}

const AppShell: React.FC<AppShellProps> = ({ className = '' }) => {
  const location = useLocation();
  const navigate = useNavigate();
  const theme = useThemePrefs();
  const playerPrefs = usePlayerPrefs();
  const viewport = useViewportProfile();
  const { toasts, pushToast, dismissToast, copyText } = useToast();
  const search = useVideoSearch();
  const detailState = useVideoDetail();

  const [overview, setOverview] = useState<OverviewStatsResponse | null>(null);
  const [readonlyMode, setReadonlyMode] = useState(false);
  const [intakeVideoId, setIntakeVideoId] = useState<number | null>(null);
  const [playingMedia, setPlayingMedia] = useState<PlayMediaTarget | null>(null);
  // 純記憶體狀態（不寫入 localStorage）：預設隱藏首頁所有縮圖
  const [showHomeCovers, setShowHomeCovers] = useState(false);

  const loadOverview = useCallback(() => {
    fetchOverviewStats()
      .then((res) => setOverview(res))
      .catch(() => {});
  }, []);

  useEffect(() => {
    fetchHealth()
      .then((res) => setReadonlyMode(Boolean(res.readonly)))
      .catch(() => {});
    loadOverview();
  }, [loadOverview]);

  const handleSaveMetadata = useCallback(
    async (payload: VideoPatchPayload) => {
      try {
        await detailState.saveMetadata(payload);
        pushToast('作品元數據已儲存並同步 FTS5 索引', 'success');
        search.refresh();
        loadOverview();
      } catch (err: unknown) {
        pushToast(err instanceof Error ? err.message : '儲存失敗', 'error');
      }
    },
    [detailState, pushToast, search, loadOverview]
  );

  const handleIntakeCompleted = useCallback(
    (job: { readonly video_id: number | null; readonly canonical_code: string; readonly result_summary: string | null }) => {
      pushToast(
        job.result_summary || `已完成入庫：${job.canonical_code}`,
        'success'
      );
      search.refresh();
      loadOverview();
      if (job.video_id !== null && detailState.selectedId === job.video_id) {
        detailState.openVideo(job.video_id);
      }
    },
    [pushToast, search, loadOverview, detailState]
  );

  const handleCoverFilled = useCallback(
    (videoId: number) => {
      if (detailState.selectedId === videoId) {
        detailState.reloadDetail(true);
      }
      search.refresh();
      loadOverview();
    },
    [detailState, search, loadOverview]
  );

  const handleStreamProbed = useCallback(
    (videoId: number) => {
      if (detailState.selectedId === videoId) {
        detailState.reloadDetail(true);
      }
    },
    [detailState]
  );

  const handleToggleFavorite = useCallback(
    async (videoId: number, nextFavorite: boolean) => {
      if (readonlyMode) return;
      // 樂觀更新：立即切換星星並保留當前卡片（防手滑誤取消）
      search.patchItemFavorite(videoId, nextFavorite);
      detailState.patchDetailFavorite(videoId, nextFavorite);
      try {
        const res = await setVideoFavorite(videoId, nextFavorite);
        search.patchItemFavorite(res.video_id, res.is_favorite);
        detailState.patchDetailFavorite(res.video_id, res.is_favorite, res.favorited_at);
        pushToast(
          res.is_favorite ? '已加入我的最愛' : '已取消我的最愛',
          'success'
        );
      } catch (err: unknown) {
        // 失敗回滾
        search.patchItemFavorite(videoId, !nextFavorite);
        detailState.patchDetailFavorite(videoId, !nextFavorite);
        pushToast(err instanceof Error ? err.message : '更新我的最愛失敗', 'error');
      }
    },
    [readonlyMode, search, detailState, pushToast]
  );

  const handleSelectActorGlobal = useCallback(
    (actorName: string) => {
      search.updateFilter('actor', actorName);
      if (location.pathname !== '/') {
        navigate('/');
      }
    },
    [search, location.pathname, navigate]
  );

  // 平板 / Pixel Fold 11 在首頁且為自適應雙欄時，由右欄內嵌顯示詳情，不重複彈出抽屜
  const isInlineSplitActive =
    location.pathname === '/' &&
    viewport === 'foldable' &&
    theme.layoutMode === 'auto';

  const { closeVideo } = detailState;
  const prevPathnameRef = useRef(location.pathname);
  const wasInlineSplitRef = useRef(isInlineSplitActive);
  const hasVideoHash = /^#video=\d+$/.test(location.hash);
  const leavingRoute = prevPathnameRef.current !== location.pathname;
  const leavingInlineSplit = wasInlineSplitRef.current && !isInlineSplitActive;

  useEffect(() => {
    const pathChanged = prevPathnameRef.current !== location.pathname;
    const exitedInlineSplit = wasInlineSplitRef.current && !isInlineSplitActive;
    if (exitedInlineSplit || (pathChanged && !hasVideoHash)) {
      closeVideo();
    }
    prevPathnameRef.current = location.pathname;
    wasInlineSplitRef.current = isInlineSplitActive;
  }, [location.pathname, hasVideoHash, isInlineSplitActive, closeVideo]);

  return (
    <div className={`relative min-h-dvh bg-canvas text-ink dark:bg-canvas dark:text-ink ${className}`}>
      <AmbientOrb />

      <TopNavBar
        colorMode={theme.colorMode}
        pathMode={theme.pathMode}
        overview={overview}
        readonlyMode={readonlyMode}
        showHomeCovers={showHomeCovers}
        onToggleHomeCovers={() => setShowHomeCovers((v) => !v)}
        onToggleColorMode={theme.toggleColorMode}
        onChangePathMode={theme.setPathMode}
      />

      {/* 電腦桌面居中寬幅容器 / 平板摺疊屏全寬適配 / 手機預留底部導覽塢空間 */}
      <main className="mx-auto w-full max-w-stage px-3 pb-24 pt-4 sm:px-5 sm:pt-6 md:pb-12">
        <Routes>
          <Route
            path="/"
            element={
              <CatalogPage
                pathMode={theme.pathMode}
                layoutMode={theme.layoutMode}
                viewport={viewport}
                overview={overview}
                query={search.query}
                result={search.result}
                loading={search.loading}
                error={search.error}
                selectedVideoId={detailState.selectedId}
                detail={detailState.detail}
                detailLoading={detailState.loading}
                detailSaving={detailState.saving}
                detailError={detailState.error}
                readonlyMode={readonlyMode}
                showHomeCovers={showHomeCovers}
                onUpdateFilter={search.updateFilter}
                onApplyFacetFilter={search.applyFacetFilter}
                onResetFilters={search.resetFilters}
                onChangeLayoutMode={theme.setLayoutMode}
                onOpenVideo={detailState.openVideo}
                onSaveMetadata={handleSaveMetadata}
                onCoverFilled={handleCoverFilled}
                onOpenIntake={setIntakeVideoId}
                onPlayMedia={setPlayingMedia}
                onToggleFavorite={readonlyMode ? undefined : handleToggleFavorite}
                onCopyText={copyText}
                onNotify={pushToast}
              />
            }
          />
          <Route
            path="/ops"
            element={
              <SystemOpsPage
                overview={overview}
                pathMode={theme.pathMode}
                readonlyMode={readonlyMode}
                playerEngine={playerPrefs.playerEngine}
                onChangePlayerEngine={playerPrefs.setPlayerEngine}
                onRefreshOverview={loadOverview}
                onOpenVideo={detailState.openVideo}
                onCopyText={copyText}
                onNotify={pushToast}
              />
            }
          />
          <Route path="/lookup" element={<Navigate to="/" replace />} />
          <Route path="/triage" element={<Navigate to="/" replace />} />
        </Routes>
      </main>

      <MobileBottomDock readonlyMode={readonlyMode} />

      <DetailDrawer
        open={
          detailState.selectedId !== null &&
          !isInlineSplitActive &&
          !leavingInlineSplit &&
          !(leavingRoute && !hasVideoHash)
        }
        detail={detailState.detail}
        loading={detailState.loading}
        saving={detailState.saving}
        error={detailState.error}
        pathMode={theme.pathMode}
        readonlyMode={readonlyMode}
        onClose={detailState.closeVideo}
        onSelectActor={handleSelectActorGlobal}
        onCopyText={copyText}
        onSaveMetadata={handleSaveMetadata}
        onCoverFilled={handleCoverFilled}
        onOpenIntake={setIntakeVideoId}
        onPlayMedia={setPlayingMedia}
        onToggleFavorite={readonlyMode ? undefined : handleToggleFavorite}
        onNotify={pushToast}
      />

      {!readonlyMode && (
        <>
          <IntakeModal
            videoId={intakeVideoId}
            onClose={() => setIntakeVideoId(null)}
            onCompleted={handleIntakeCompleted}
            onGoToJobs={() => navigate('/ops?tab=jobs')}
          />
          <VideoPlayerModal
            target={playingMedia}
            engine={playerPrefs.playerEngine}
            onChangeEngine={playerPrefs.setPlayerEngine}
            onClose={() => setPlayingMedia(null)}
            onStreamProbed={handleStreamProbed}
          />
        </>
      )}

      <ToastHost toasts={toasts} onDismiss={dismissToast} />
    </div>
  );
};

export interface AppProps {
  readonly basename?: string;
}

export const App: React.FC<AppProps> = ({ basename = '/' }) => {
  return (
    <BrowserRouter basename={basename}>
      <AppShell />
    </BrowserRouter>
  );
};

export default App;
