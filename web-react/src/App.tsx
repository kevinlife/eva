import React, { useCallback, useEffect, useState } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
import { fetchHealth, fetchOverviewStats } from './api/client';
import AmbientOrb from './components/AmbientOrb';
import DetailDrawer from './components/DetailDrawer';
import IntakeModal from './components/IntakeModal';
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
import SystemOpsPage from './pages/SystemOpsPage';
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
  const [intakeVideoId, setIntakeVideoId] = useState<number | null>(null);
  const [triageVersion, setTriageVersion] = useState(0);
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
      <AmbientOrb />

      <TopNavBar
        colorMode={theme.colorMode}
        pathMode={theme.pathMode}
        overview={overview}
        scanRunning={Boolean(scanner.status?.running)}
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
                onResetFilters={search.resetFilters}
                onChangeLayoutMode={theme.setLayoutMode}
                onOpenVideo={detailState.openVideo}
                onSaveMetadata={handleSaveMetadata}
                onOpenPromote={setPromoteVideoId}
                onOpenIntake={setIntakeVideoId}
                onCopyText={copyText}
                onNotify={pushToast}
              />
            }
          />
          <Route
            path="/lookup"
            element={
              <Navigate
                to={`/ops?tab=lookup${
                  location.search ? `&${location.search.replace(/^\?/, '')}` : ''
                }`}
                replace
              />
            }
          />
          <Route
            path="/triage"
            element={
              readonlyMode ? (
                <Navigate to="/" replace />
              ) : (
                <Navigate to="/ops?tab=triage" replace />
              )
            }
          />
          <Route
            path="/ops"
            element={
              <SystemOpsPage
                overview={overview}
                pathMode={theme.pathMode}
                scanRunning={Boolean(scanner.status?.running)}
                triageVersion={triageVersion}
                readonlyMode={readonlyMode}
                onRefreshOverview={loadOverview}
                onOpenScanModal={() => setScanModalOpen(true)}
                onOpenVideo={detailState.openVideo}
                onOpenPromote={setPromoteVideoId}
                onCopyText={copyText}
                onNotify={pushToast}
              />
            }
          />
        </Routes>
      </main>

      <MobileBottomDock readonlyMode={readonlyMode} />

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
        onOpenIntake={setIntakeVideoId}
        onNotify={pushToast}
      />

      {!readonlyMode && (
        <>
          <PromoteModal
            videoId={promoteVideoId}
            onClose={() => setPromoteVideoId(null)}
            onPromoted={handlePromoted}
          />

          <IntakeModal
            videoId={intakeVideoId}
            onClose={() => setIntakeVideoId(null)}
            onCompleted={handleIntakeCompleted}
            onGoToJobs={() => navigate('/ops?tab=jobs')}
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
