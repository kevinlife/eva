import React, { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  Database,
  Download,
  Flame,
  FolderInput,
  Globe,
  Languages,
  Play,
  RefreshCw,
  Wrench,
  XCircle,
} from 'lucide-react';
import {
  fetchTransferJobs,
  refreshMountStatus,
  simulateMountStatus,
  triggerDbBackup,
  triggerTranslateMissingSeries,
} from '../api/client';
import HotQueryPanel from '../components/HotQueryPanel';
import OnlineSearchPanel from '../components/OnlineSearchPanel';
import TransferJobsPanel from '../components/TransferJobsPanel';
import { formatBytes, formatNumber } from '../data/mockData';
import type { OverviewStatsResponse, PathMode, PlayerEngine } from '../types/eva';

type OpsTab = 'overview' | 'hot' | 'jobs' | 'online';

export interface SystemOpsPageProps {
  readonly overview: OverviewStatsResponse | null;
  readonly pathMode: PathMode;
  readonly readonlyMode?: boolean;
  readonly playerEngine?: PlayerEngine;
  readonly onChangePlayerEngine?: (engine: PlayerEngine) => void;
  readonly onRefreshOverview: () => void;
  readonly onOpenVideo: (videoId: number) => void;
  readonly onCopyText: (text: string, label: string) => void;
  readonly onNotify: (text: string, tone?: 'info' | 'success' | 'error') => void;
}

export const SystemOpsPage: React.FC<SystemOpsPageProps> = ({
  overview,
  readonlyMode = false,
  playerEngine = 'xgplayer',
  onChangePlayerEngine,
  onRefreshOverview,
  onOpenVideo,
  onNotify,
}) => {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const [backingUp, setBackingUp] = useState(false);
  const [translatingSeries, setTranslatingSeries] = useState(false);
  const [checkingMounts, setCheckingMounts] = useState(false);
  const [simulatingRoot, setSimulatingRoot] = useState<string | null>(null);
  const [activeJobCount, setActiveJobCount] = useState(0);
  const [showOfflineRoots, setShowOfflineRoots] = useState(false);
  const [showRetiredRoots, setShowRetiredRoots] = useState(false);

  const rawTab = (searchParams.get('tab') || 'overview').toLowerCase();
  const activeTab: OpsTab =
    rawTab === 'hot' && !readonlyMode
      ? 'hot'
      : rawTab === 'jobs' && !readonlyMode
        ? 'jobs'
        : rawTab === 'online' && !readonlyMode
          ? 'online'
          : 'overview';

  const handleSelectTab = (tab: OpsTab) => {
    const next = new URLSearchParams(searchParams);
    if (tab === 'overview') {
      next.delete('tab');
    } else {
      next.set('tab', tab);
    }
    setSearchParams(next, { replace: true });
  };

  useEffect(() => {
    if (activeTab === 'overview') {
      onRefreshOverview();
    }
  }, [activeTab, onRefreshOverview]);

  useEffect(() => {
    if (readonlyMode) return;
    fetchTransferJobs({ status: 'active', page: 1, page_size: 1 })
      .then((res) => setActiveJobCount(res.active_count))
      .catch(() => {});
  }, [readonlyMode, activeTab]);

  const handleBackup = async () => {
    setBackingUp(true);
    try {
      const res = await triggerDbBackup();
      onNotify(
        `線上備份完成：${res.filename}（${formatBytes(res.size_bytes)}）`,
        'success'
      );
      onRefreshOverview();
    } catch (err: unknown) {
      onNotify(err instanceof Error ? err.message : '線上備份失敗', 'error');
    } finally {
      setBackingUp(false);
    }
  };

  const handleTranslateSeries = async () => {
    setTranslatingSeries(true);
    try {
      const res = await triggerTranslateMissingSeries();
      if (res.attempted === 0) {
        onNotify('目前所有系列皆已有繁體中文對照，無須補齊。', 'info');
      } else if (res.failed === 0) {
        onNotify(
          `系列翻譯補齊完成：新增 ${res.translated} 筆（剩餘未翻譯 ${res.remaining_untranslated} 筆）`,
          'success'
        );
      } else {
        onNotify(
          `系列翻譯補齊完成：新增 ${res.translated} 筆、失敗 ${res.failed} 筆（剩餘 ${res.remaining_untranslated} 筆，可稍後重試）`,
          res.translated > 0 ? 'info' : 'error'
        );
      }
      onRefreshOverview();
    } catch (err: unknown) {
      onNotify(err instanceof Error ? err.message : '補齊未翻譯系列失敗', 'error');
    } finally {
      setTranslatingSeries(false);
    }
  };

  const handleRefreshMounts = async () => {
    setCheckingMounts(true);
    try {
      await refreshMountStatus();
      onNotify('已完成儲存池掛載狀態檢測（已清除模擬狀態）', 'success');
      onRefreshOverview();
    } catch (err: unknown) {
      onNotify(err instanceof Error ? err.message : '掛載狀態檢測失敗', 'error');
    } finally {
      setCheckingMounts(false);
    }
  };

  const handleSimulateMount = async (rootCode: string, nextOnline: boolean) => {
    setSimulatingRoot(rootCode);
    try {
      await simulateMountStatus(rootCode, nextOnline);
      onNotify(
        `已模擬 ${rootCode} 為「${nextOnline ? '在線' : '離線'}」（僅記憶體狀態，未更動實體掛載）`,
        'info'
      );
      onRefreshOverview();
    } catch (err: unknown) {
      onNotify(err instanceof Error ? err.message : '模擬狀態切換失敗', 'error');
    } finally {
      setSimulatingRoot(null);
    }
  };

  const tabs: readonly { readonly id: OpsTab; readonly label: string; readonly icon: React.ReactNode }[] = [
    {
      id: 'overview',
      label: readonlyMode ? '典藏統計' : '系統總覽',
      icon: <Wrench className="h-3.5 w-3.5" />,
    },
    ...(!readonlyMode
      ? [
          {
            id: 'hot' as OpsTab,
            label: '熱門查詢',
            icon: <Flame className="h-3.5 w-3.5" />,
          },
          {
            id: 'jobs' as OpsTab,
            label: '搬移任務',
            icon: <FolderInput className="h-3.5 w-3.5" />,
          },
          {
            id: 'online' as OpsTab,
            label: '線上查詢',
            icon: <Globe className="h-3.5 w-3.5" />,
          },
        ]
      : []),
  ];

  return (
    <div className="space-y-5">
      {/* 系統維運分頁切換列（非唯讀模式下顯示系統總覽、搬移任務、線上查詢；唯讀模式僅單頁故隱藏） */}
      {tabs.length > 1 && (
        <div className="flex flex-wrap items-center gap-2 rounded-theme-card border border-hairline bg-surface p-2 shadow-theme-card dark:border-hairline dark:bg-surface">
          {tabs.map((tab) => {
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => handleSelectTab(tab.id)}
                className={`tactile-press inline-flex items-center gap-1.5 rounded-theme-pill px-4 py-1.5 text-xs font-semibold transition-all ${
                  active
                    ? 'bg-accent text-white shadow-theme-btn dark:bg-accent dark:text-canvas'
                    : 'border border-transparent text-ink-muted hover:bg-subtle hover:text-ink dark:text-ink-muted dark:hover:bg-subtle dark:hover:text-ink'
                }`}
              >
                {tab.icon}
                <span>{tab.label}</span>
                {tab.id === 'jobs' && activeJobCount > 0 && (
                  <span
                    className={`inline-flex items-center gap-1 rounded-theme-pill px-1.5 py-0.5 font-mono text-[10px] font-bold ${
                      active
                        ? 'bg-surface/25 text-white dark:bg-canvas/25 dark:text-canvas'
                        : 'bg-accent-soft text-accent dark:bg-accent-soft dark:text-accent'
                    }`}
                  >
                    <span className="h-1.5 w-1.5 animate-pulse rounded-theme-pill bg-current" />
                    {activeJobCount}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      )}

      {activeTab === 'hot' && !readonlyMode && (
        <HotQueryPanel
          onSelectFacet={(type, value) =>
            navigate(`/?${type}=${encodeURIComponent(value)}`)
          }
        />
      )}

      {activeTab === 'jobs' && !readonlyMode && (
        <TransferJobsPanel
          onOpenVideo={onOpenVideo}
          onActiveCountChange={setActiveJobCount}
        />
      )}

      {activeTab === 'online' && !readonlyMode && (
        <OnlineSearchPanel
          onOpenVideo={onOpenVideo}
          onImportCompleted={onRefreshOverview}
          onNotify={onNotify}
        />
      )}

      {activeTab === 'overview' && (
        <>
          {/* 系統操作與資料庫健康度 */}
          <section className="rounded-theme-card border border-hairline bg-surface p-5 shadow-theme-card dark:border-hairline dark:bg-surface">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h1 className="inline-flex items-center gap-2 font-display text-lg font-bold text-ink dark:text-ink sm:text-xl">
                  <Database className="h-5 w-5 text-accent dark:text-accent" />
                  <span>
                    {readonlyMode ? '典藏統計與儲存池狀態（唯讀模式）' : '系統維運、儲存池狀態與備份'}
                  </span>
                </h1>
                <p className="mt-1 font-mono text-xs text-ink-muted dark:text-ink-muted">
                  mv.db 大小：{formatBytes(overview?.db_size_bytes)} · SQLite WAL + FTS5 Trigram
                </p>
              </div>
            </div>

            {/* 核心計數矩陣 */}
            {overview && (
              <div className="mt-5 grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-5">
                {[
                  ['有番號作品', formatNumber(overview.counts.coded_videos)],
                  ['中字作品 (_C)', formatNumber(overview.counts.ch_sub_videos)],
                  ['清晰無碼 (_LTX)', formatNumber(overview.counts.ltx_magnets)],
                  ['已鎖定元數據', formatNumber(overview.counts.locked_videos)],
                  ['缺片名待補完', formatNumber(overview.counts.code_only_videos)],
                  ['本機封面檔數', formatNumber(overview.counts.nas_cover_files)],
                  ['現役位置節點', formatNumber(overview.counts.active_locations)],
                  ['歷史遷出位置', formatNumber(overview.counts.historical_locations)],
                  ['路徑遷移事件', formatNumber(overview.counts.total_transitions)],
                  ['磁力連結總數', formatNumber(overview.counts.total_magnets)],
                ].map(([label, val]) => (
                  <div
                    key={label}
                    className="rounded-theme-input border border-hairline bg-subtle/55 p-3 dark:border-hairline dark:bg-subtle/55"
                  >
                    <div className="text-[11px] text-ink-muted dark:text-ink-muted">{label}</div>
                    <div className="mt-1 font-mono text-sm font-semibold tabular-nums text-ink dark:text-ink">
                      {val}
                    </div>
                  </div>
                ))}
              </div>
            )}

            {/* 維運偏好與快速操作列（僅非唯讀模式顯示） */}
            {!readonlyMode && (
              <div className="mt-4 space-y-2.5">
                {onChangePlayerEngine && (
                  <div className="flex flex-wrap items-center justify-between gap-3 rounded-theme-input border border-hairline bg-subtle/45 px-4 py-3 text-xs dark:border-hairline dark:bg-subtle/45">
                    <div className="flex items-center gap-2">
                      <Play className="h-4 w-4 shrink-0 text-accent dark:text-accent" />
                      <div>
                        <div className="font-semibold text-ink dark:text-ink">線上播放器引擎</div>
                        <div className="text-[11px] text-ink-muted dark:text-ink-muted">
                          預設西瓜播放器（行動端／Pixel Fold 手勢佳）；僅套用於本裝置瀏覽器。
                        </div>
                      </div>
                    </div>

                    <div
                      role="group"
                      aria-label="線上播放器引擎選擇"
                      className="flex items-center rounded-theme-pill border border-hairline bg-surface p-0.5 dark:border-hairline dark:bg-surface"
                    >
                      <button
                        type="button"
                        onClick={() => {
                          onChangePlayerEngine('xgplayer');
                          onNotify('已切換為西瓜播放器（xgplayer）', 'success');
                        }}
                        className={`tactile-press rounded-theme-pill px-3.5 py-1.5 text-xs font-semibold transition-all ${
                          playerEngine === 'xgplayer'
                            ? 'bg-accent text-white shadow-theme-btn dark:bg-accent dark:text-canvas'
                            : 'text-ink-muted hover:text-ink dark:text-ink-muted dark:hover:text-ink'
                        }`}
                      >
                        西瓜 (xgplayer)
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          onChangePlayerEngine('native');
                          onNotify('已切換為原生播放器（hls.js）', 'success');
                        }}
                        className={`tactile-press rounded-theme-pill px-3.5 py-1.5 text-xs font-semibold transition-all ${
                          playerEngine === 'native'
                            ? 'bg-accent text-white shadow-theme-btn dark:bg-accent dark:text-canvas'
                            : 'text-ink-muted hover:text-ink dark:text-ink-muted dark:hover:text-ink'
                        }`}
                      >
                        原生 (hls.js)
                      </button>
                    </div>
                  </div>
                )}

                <div className="flex flex-wrap items-center justify-between gap-3 rounded-theme-input border border-hairline bg-subtle/45 px-4 py-3 text-xs dark:border-hairline dark:bg-subtle/45">
                  <div className="flex items-center gap-2">
                    <Languages className="h-4 w-4 shrink-0 text-accent dark:text-accent" />
                    <div>
                      <div className="font-semibold text-ink dark:text-ink">系列繁體中文對照</div>
                      <div className="text-[11px] text-ink-muted dark:text-ink-muted">
                        {(overview?.counts.untranslated_series ?? 0) > 0
                          ? `目前尚有 ${overview?.counts.untranslated_series} 個新系列待翻譯；透過免費端點補齊（不覆蓋人工譯文）。`
                          : '目前所有系列皆已有繁體中文對照（不覆蓋既有譯文）。'}
                      </div>
                    </div>
                  </div>

                  <button
                    type="button"
                    disabled={translatingSeries}
                    onClick={handleTranslateSeries}
                    title="掃描並透過免費翻譯端點補齊尚未翻譯的新系列（不覆蓋既有譯文）"
                    className="tactile-press inline-flex items-center gap-1.5 rounded-theme-pill border border-hairline bg-surface px-4 py-1.5 text-xs font-semibold text-ink shadow-theme-btn hover:border-accent/60 disabled:opacity-50 dark:border-hairline dark:bg-surface dark:text-ink"
                  >
                    {translatingSeries ? (
                      <RefreshCw className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Languages className="h-3.5 w-3.5 text-accent dark:text-accent" />
                    )}
                    <span>
                      {translatingSeries
                        ? '翻譯補齊中…'
                        : `補齊未翻譯系列${
                            (overview?.counts.untranslated_series ?? 0) > 0
                              ? ` (${overview?.counts.untranslated_series})`
                              : ''
                          }`}
                    </span>
                  </button>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-3 rounded-theme-input border border-hairline bg-subtle/45 px-4 py-3 text-xs dark:border-hairline dark:bg-subtle/45">
                  <div className="flex items-center gap-2">
                    <Download className="h-4 w-4 shrink-0 text-stock dark:text-stock" />
                    <div>
                      <div className="font-semibold text-ink dark:text-ink">資料庫線上備份</div>
                      <div
                        title={
                          overview?.last_backup
                            ? `${overview.last_backup.filename} · ${formatBytes(overview.last_backup.size_bytes)}`
                            : '尚未建立備份檔案'
                        }
                        className="text-[11px] text-ink-muted dark:text-ink-muted"
                      >
                        {overview?.last_backup ? (
                          <span className="font-mono">
                            上次備份：{overview.last_backup.created_at}（
                            {formatBytes(overview.last_backup.size_bytes)}）
                          </span>
                        ) : (
                          '尚未建立備份檔案；採 SQLite WAL 熱備份不中斷服務。'
                        )}
                      </div>
                    </div>
                  </div>

                  <button
                    type="button"
                    disabled={backingUp}
                    onClick={handleBackup}
                    className="tactile-press inline-flex items-center gap-1.5 rounded-theme-pill border border-hairline bg-surface px-4 py-1.5 text-xs font-semibold text-ink shadow-theme-btn hover:border-stock disabled:opacity-50 dark:border-hairline dark:bg-surface dark:text-ink"
                  >
                    {backingUp ? (
                      <RefreshCw className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Download className="h-3.5 w-3.5 text-stock dark:text-stock" />
                    )}
                    <span>{backingUp ? '備份中…' : '線上備份'}</span>
                  </button>
                </div>
              </div>
            )}
          </section>

          {/* 儲存池掛載狀態（首次偵測快取＋手動「掛載狀態檢測」、模擬在線／離線開關、退役池預設收合） */}
          {overview && (() => {
            const sortedRoots = [...overview.storage_roots].sort((a, b) =>
              a.root_code.localeCompare(b.root_code, 'en', { sensitivity: 'base' })
            );
            const activePoolRoots = sortedRoots.filter((r) => r.is_active === 1);
            const retiredRoots = sortedRoots.filter((r) => r.is_active !== 1);
            const mountedRoots = activePoolRoots.filter((r) => r.mounted);
            const offlineRoots = activePoolRoots.filter((r) => !r.mounted);

            const renderRootCard = (
              root: OverviewStatsResponse['storage_roots'][number],
              isRetired = false
            ) => {
              const isBusy = simulatingRoot === root.root_code;
              return (
                <div
                  key={root.root_code}
                  className={`rounded-theme-input border border-hairline p-3.5 text-xs dark:border-hairline ${
                    isRetired
                      ? 'bg-subtle/25 opacity-80 dark:bg-subtle/25'
                      : 'bg-subtle/45 dark:bg-subtle/45'
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex min-w-0 items-center gap-2">
                      <span className="font-mono font-bold text-ink dark:text-ink">
                        {root.root_code}
                      </span>
                      <span className="truncate text-ink-muted dark:text-ink-muted">
                        {root.display_name}
                      </span>
                      {!isRetired && root.simulated && (
                        <span className="shrink-0 rounded-theme-pill bg-gold-soft px-1.5 py-0.5 text-[10px] font-semibold text-gold dark:bg-gold-soft dark:text-gold">
                          模擬
                        </span>
                      )}
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      {isRetired ? (
                        <span className="inline-flex shrink-0 items-center gap-1 rounded-theme-pill bg-surface px-2 py-0.5 text-[10px] font-semibold text-ink-muted dark:bg-surface dark:text-ink-muted">
                          <XCircle className="h-3 w-3" />
                          已退役
                        </span>
                      ) : (
                        <>
                          {!readonlyMode && (
                            <div
                              className="inline-flex items-center rounded-theme-pill border border-hairline bg-surface p-0.5 text-[10px] font-semibold dark:border-hairline dark:bg-surface"
                              title="僅模擬顯示與播放按鈕狀態，不會變更實體環境掛載"
                            >
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => handleSimulateMount(root.root_code, true)}
                                className={`rounded-theme-pill px-2 py-0.5 transition-colors disabled:opacity-50 ${
                                  root.mounted
                                    ? 'bg-stock-soft text-stock dark:bg-stock-soft dark:text-stock'
                                    : 'text-ink-muted hover:text-ink dark:text-ink-muted dark:hover:text-ink'
                                }`}
                              >
                                在線
                              </button>
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => handleSimulateMount(root.root_code, false)}
                                className={`rounded-theme-pill px-2 py-0.5 transition-colors disabled:opacity-50 ${
                                  !root.mounted
                                    ? 'bg-subtle text-ink dark:bg-subtle dark:text-ink'
                                    : 'text-ink-muted hover:text-ink dark:text-ink-muted dark:hover:text-ink'
                                }`}
                              >
                                離線
                              </button>
                            </div>
                          )}
                          <span
                            className={`inline-flex shrink-0 items-center gap-1 rounded-theme-pill px-2 py-0.5 text-[10px] font-semibold ${
                              root.mounted
                                ? 'bg-stock-soft text-stock dark:bg-stock-soft dark:text-stock'
                                : 'bg-surface text-ink-muted dark:bg-surface dark:text-ink-muted'
                            }`}
                          >
                            {root.mounted ? (
                              <>
                                <CheckCircle2 className="h-3 w-3" />
                                已掛載
                              </>
                            ) : (
                              <>
                                <XCircle className="h-3 w-3" />
                                未掛載 / 離線
                              </>
                            )}
                          </span>
                        </>
                      )}
                    </div>
                  </div>
                  <div className="mt-1.5 break-all font-mono text-[11px] text-ink-muted dark:text-ink-muted">
                    {root.nas_linux_path}
                  </div>
                  <div className="mt-2 flex items-center gap-3 font-mono text-[11px] tabular-nums text-ink-muted dark:text-ink-muted">
                    <span>
                      {root.root_id < 0 ? '待入庫檔案' : '現役檔案'}：{formatNumber(root.present_files)}
                    </span>
                    <span>影片檔：{formatNumber(root.present_videos)}</span>
                  </div>
                </div>
              );
            };

            return (
              <section className="rounded-theme-card border border-hairline bg-surface p-5 shadow-theme-card dark:border-hairline dark:bg-surface">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="font-display text-base font-bold text-ink dark:text-ink">
                    儲存池與冷熱分離掛載狀態（storage_roots）
                  </h2>
                  <div className="flex flex-wrap items-center gap-2.5">
                    {overview.mount_checked_at && (
                      <span className="inline-flex items-center gap-1 font-mono text-[11px] text-ink-muted dark:text-ink-muted">
                        <Clock className="h-3 w-3" />
                        上次檢測：{overview.mount_checked_at}
                      </span>
                    )}
                    <span className="font-mono text-[11px] text-ink-muted dark:text-ink-muted">
                      在線 {mountedRoots.length} · 離線 {offlineRoots.length}
                    </span>
                    {!readonlyMode && (
                      <button
                        type="button"
                        disabled={checkingMounts}
                        onClick={handleRefreshMounts}
                        title="重新檢測所有現役儲存池實體掛載狀態，並清除模擬切換狀態"
                        className="tactile-press inline-flex items-center gap-1.5 rounded-theme-pill border border-hairline bg-subtle px-3 py-1 text-xs font-semibold text-ink shadow-theme-btn hover:border-accent/50 disabled:opacity-50 dark:border-hairline dark:bg-subtle dark:text-ink"
                      >
                        <RefreshCw className={`h-3.5 w-3.5 ${checkingMounts ? 'animate-spin' : ''}`} />
                        <span>{checkingMounts ? '檢測中…' : '掛載狀態檢測'}</span>
                      </button>
                    )}
                  </div>
                </div>

                {mountedRoots.length > 0 ? (
                  <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2">
                    {mountedRoots.map((r) => renderRootCard(r, false))}
                  </div>
                ) : (
                  <div className="mt-3 rounded-theme-input border border-dashed border-hairline bg-subtle/35 px-4 py-5 text-center text-xs text-ink-muted dark:border-hairline dark:bg-subtle/35 dark:text-ink-muted">
                    目前沒有在線掛載的儲存池。
                  </div>
                )}

                {offlineRoots.length > 0 && (
                  <div className="mt-4">
                    <button
                      type="button"
                      aria-expanded={showOfflineRoots}
                      onClick={() => setShowOfflineRoots((v) => !v)}
                      className="tactile-press flex w-full items-center justify-between gap-2 rounded-theme-input border border-hairline bg-subtle/50 px-3.5 py-2 text-xs font-medium text-ink-muted hover:border-accent/40 hover:text-ink dark:border-hairline dark:bg-subtle/50 dark:text-ink-muted dark:hover:text-ink"
                    >
                      <span className="inline-flex items-center gap-1.5">
                        {showOfflineRoots ? (
                          <ChevronDown className="h-4 w-4" />
                        ) : (
                          <ChevronRight className="h-4 w-4" />
                        )}
                        <span>未掛載 / 離線儲存池（{offlineRoots.length}）</span>
                      </span>
                      <span className="text-[11px]">
                        {showOfflineRoots ? '點擊收合' : '點擊展開'}
                      </span>
                    </button>

                    {showOfflineRoots && (
                      <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2">
                        {offlineRoots.map((r) => renderRootCard(r, false))}
                      </div>
                    )}
                  </div>
                )}

                {retiredRoots.length > 0 && (
                  <div className="mt-4">
                    <button
                      type="button"
                      aria-expanded={showRetiredRoots}
                      onClick={() => setShowRetiredRoots((v) => !v)}
                      className="tactile-press flex w-full items-center justify-between gap-2 rounded-theme-input border border-hairline bg-subtle/35 px-3.5 py-2 text-xs font-medium text-ink-muted hover:border-hairline hover:text-ink dark:border-hairline dark:bg-subtle/35 dark:text-ink-muted dark:hover:text-ink"
                    >
                      <span className="inline-flex items-center gap-1.5">
                        {showRetiredRoots ? (
                          <ChevronDown className="h-4 w-4" />
                        ) : (
                          <ChevronRight className="h-4 w-4" />
                        )}
                        <span>已退役歷史池（{retiredRoots.length}）</span>
                      </span>
                      <span className="text-[11px]">
                        {showRetiredRoots ? '點擊收合' : '點擊展開'}
                      </span>
                    </button>

                    {showRetiredRoots && (
                      <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2">
                        {retiredRoots.map((r) => renderRootCard(r, true))}
                      </div>
                    )}
                  </div>
                )}
              </section>
            );
          })()}

          {/* 近期掃描與匯入紀錄 */}
          {overview && overview.recent_runs.length > 0 && (
            <section className="rounded-theme-card border border-hairline bg-surface p-5 shadow-theme-card dark:border-hairline dark:bg-surface">
              <h2 className="font-display text-base font-bold text-ink dark:text-ink">
                近期任務稽核紀錄（ingestion_runs）
              </h2>
              <div className="mt-3 overflow-x-auto">
                <table className="w-full min-w-[600px] text-left text-xs">
                  <thead>
                    <tr className="border-b border-hairline font-mono text-[11px] text-ink-muted dark:border-hairline dark:text-ink-muted">
                      <th className="py-2 pr-3">ID</th>
                      <th className="py-2 pr-3">類型</th>
                      <th className="py-2 pr-3">目標</th>
                      <th className="py-2 pr-3">時間</th>
                      <th className="py-2 pr-3">掃描 / 新增 / 搬移</th>
                      <th className="py-2">狀態</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-hairline/60 dark:divide-hairline/60">
                    {overview.recent_runs.map((run) => (
                      <tr key={run.run_id} className="font-mono text-[11px] tabular-nums">
                        <td className="py-2 pr-3 text-ink-muted dark:text-ink-muted">#{run.run_id}</td>
                        <td className="py-2 pr-3 font-medium text-ink dark:text-ink">{run.runner_type}</td>
                        <td className="max-w-[180px] truncate py-2 pr-3 text-ink-muted dark:text-ink-muted">
                          {run.target || '-'}
                        </td>
                        <td className="py-2 pr-3 text-ink-muted dark:text-ink-muted">{run.started_at}</td>
                        <td className="py-2 pr-3 text-ink dark:text-ink">
                          {run.items_scanned} / +{run.items_added} / ⇄{run.items_moved}
                        </td>
                        <td className="py-2">
                          <span
                            className={`rounded-theme-pill px-2 py-0.5 text-[10px] font-semibold ${
                              run.status === 'completed'
                                ? 'bg-stock-soft text-stock dark:bg-stock-soft dark:text-stock'
                                : 'bg-danger-soft text-danger dark:bg-danger-soft dark:text-danger'
                            }`}
                          >
                            {run.status}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
};

export default SystemOpsPage;
