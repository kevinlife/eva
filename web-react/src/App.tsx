import React, { useCallback, useEffect, useState } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
import { fetchHealth, fetchOverviewStats } from './api/client';
import AmbientOrb from './components/AmbientOrb';
import DetailDrawer from './components/DetailDrawer';
import MobileBottomDock from './components/MobileBottomDock';
import PromoteModal from './components/PromoteModal';
import ScanModal from './components/ScanModal';
import ToastHost from './components/ToastHost';
import TopNavBar from './components/TopNavBar';
import { useScanner } from './hooks/useScanner';
import { useThemePrefs } from './hooks/useThemePrefs';
import { useToast } from './hooks/useToast';
import { useVideoDetail } from './hooks/useVideoDetail';
import { useVideoSearch } from './hooks/useVideoSearch';
import { useViewportProfile } from './hooks/useViewportProfile';
import CatalogPage from './pages/CatalogPage';
import LocationLookupPage from './pages/LocationLookupPage';
import SystemOpsPage from './pages/SystemOpsPage';
import TriagePage from './pages/TriagePage';
import type { OverviewStatsResponse, VideoPatchPayload } from './types/eva';

export interface AppShellProps {
  readonly className?: string;
}

const AppShell: React.FC<AppShellProps> = ({ className = '' }) => {
  const location = useLocation();
  const navigate = useNavigate();
  const theme = useThemePrefs();
  const viewport = useViewportProfile();
  const { toasts, pushToast, dismissToast, copyText } = useToast();
  const search = useVideoSearch();
  const detailState = useVideoDetail();

  const [overview, setOverview] = useState<OverviewStatsResponse | null>(null);
  const [readonlyMode, setReadonlyMode] = useState(false);
  const [scanModalOpen, setScanModalOpen] = useState(false);
  const [promoteVideoId, setPromoteVideoId] = useState<number | null>(null);
  const [triageVersion, setTriageVersion] = useState(0);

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

  const handleScanCompleted = useCallback(() => {
    pushToast('NAS 增量掃描已完成，已更新統計與作品清單', 'success');
    loadOverview();
    search.refresh();
  }, [pushToast, loadOverview, search]);

  const scanner = useScanner(handleScanCompleted);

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

  const handlePromoted = useCallback(
    (targetVideoId: number, canonicalCode: string, merged: boolean) => {
      pushToast(
        merged
          ? `已完成轉正並合併至既有作品 ${canonicalCode}`
          : `已完成轉正歸檔：${canonicalCode}`,
        'success'
      );
      setTriageVersion((v) => v + 1);
      search.refresh();
      loadOverview();
      detailState.openVideo(targetVideoId);
    },
    [pushToast, search, loadOverview, detailState]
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

  return (
    <div className={`relative min-h-dvh bg-canvas text-ink dark:bg-canvas dark:text-ink ${className}`}>
      <AmbientOrb visualStyle={theme.visualStyle} />

      <TopNavBar
        visualStyle={theme.visualStyle}
        colorMode={theme.colorMode}
        pathMode={theme.pathMode}
        overview={overview}
        scanRunning={Boolean(scanner.status?.running)}
        readonlyMode={readonlyMode}
        onToggleVisualStyle={() => {
          theme.toggleVisualStyle();
          pushToast(
            theme.visualStyle === 'healing'
              ? '已切換至風格二：絲絨映畫典藏誌'
              : '已切換至風格一：極簡溫潤治癒美學',
            'info'
          );
        }}
        onToggleColorMode={theme.toggleColorMode}
        onChangePathMode={theme.setPathMode}
        onOpenScanModal={() => setScanModalOpen(true)}
      />

      {/* 電腦桌面居中寬幅容器 / 平板摺疊屏全寬適配 / 手機預留底部導覽塢空間 */}
      <main className="mx-auto w-full max-w-stage px-3 pb-24 pt-4 sm:px-5 sm:pt-6 md:pb-12">
        <Routes>
          <Route
            path="/"
            element={
              <CatalogPage
                visualStyle={theme.visualStyle}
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
                onUpdateFilter={search.updateFilter}
                onResetFilters={search.resetFilters}
                onChangeLayoutMode={theme.setLayoutMode}
                onOpenVideo={detailState.openVideo}
                onSaveMetadata={handleSaveMetadata}
                onOpenPromote={setPromoteVideoId}
                onCopyText={copyText}
              />
            }
          />
          <Route
            path="/lookup"
            element={
              <LocationLookupPage
                pathMode={theme.pathMode}
                onOpenVideo={detailState.openVideo}
                onCopyText={copyText}
              />
            }
          />
          <Route
            path="/triage"
            element={
              readonlyMode ? (
                <Navigate to="/" replace />
              ) : (
                <TriagePage
                  refreshVersion={triageVersion}
                  onOpenVideo={detailState.openVideo}
                  onOpenPromote={setPromoteVideoId}
                  onNotify={pushToast}
                />
              )
            }
          />
          <Route
            path="/ops"
            element={
              <SystemOpsPage
                overview={overview}
                readonlyMode={readonlyMode}
                onRefreshOverview={loadOverview}
                onOpenScanModal={() => setScanModalOpen(true)}
                onNotify={pushToast}
              />
            }
          />
        </Routes>
      </main>

      <MobileBottomDock visualStyle={theme.visualStyle} readonlyMode={readonlyMode} />

      <DetailDrawer
        open={detailState.selectedId !== null && !isInlineSplitActive}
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
        onOpenPromote={setPromoteVideoId}
      />

      {!readonlyMode && (
        <>
          <PromoteModal
            videoId={promoteVideoId}
            onClose={() => setPromoteVideoId(null)}
            onPromoted={handlePromoted}
          />

          <ScanModal
            open={scanModalOpen}
            status={scanner.status}
            submitting={scanner.submitting}
            error={scanner.error}
            onClose={() => setScanModalOpen(false)}
            onRefreshStatus={scanner.refreshStatus}
            onStartScan={async (opts) => {
              await scanner.startScan(opts);
              pushToast(opts.dry_run ? '已啟動 NAS 唯讀預覽掃描' : '已啟動 NAS 正式寫入掃描', 'info');
            }}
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
