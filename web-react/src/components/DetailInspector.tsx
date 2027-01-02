import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  ArrowRight,
  Check,
  CloudDownload,
  Copy,
  Download,
  Edit3,
  ExternalLink,
  FolderInput,
  HardDrive,
  History,
  Lock,
  Magnet,
  Play,
  Save,
  Sparkles,
  Star,
  Unlock,
  X,
} from 'lucide-react';
import { fillVideoCoverFromUrl, submitMagnetDownload } from '../api/client';
import {
  ACTION_LABELS,
  LOCATION_STATE_LABELS,
  formatBytes,
  formatSeriesBilingual,
} from '../data/mockData';
import type {
  DownloadTool,
  MagnetItem,
  PathMode,
  PilotMetadataCandidate,
  PlayMediaTarget,
  VideoDetailResponse,
  VideoPatchPayload,
} from '../types/eva';
import CoverImage from './CoverImage';
import MetadataLookupModal from './MetadataLookupModal';
import VideoBadges from './VideoBadges';

function truncateMagnetName(name: string, maxLen = 64): string {
  const s = name.trim();
  return s.length > maxLen ? `${s.slice(0, maxLen)}…` : s;
}

export interface DetailInspectorProps {
  readonly detail: VideoDetailResponse | null;
  readonly loading: boolean;
  readonly saving: boolean;
  readonly error: string | null;
  readonly pathMode: PathMode;
  readonly showCloseButton?: boolean;
  readonly readonlyMode?: boolean;
  readonly hideCover?: boolean;
  readonly onClose?: () => void;
  readonly onSelectActor: (actorName: string) => void;
  readonly onCopyText: (text: string, label: string) => void;
  readonly onSaveMetadata: (payload: VideoPatchPayload) => Promise<void>;
  readonly onCoverFilled?: (videoId: number) => void;
  readonly onOpenIntake?: (videoId: number) => void;
  readonly onPlayMedia?: (target: PlayMediaTarget) => void;
  readonly onToggleFavorite?: (videoId: number, nextFavorite: boolean) => void;
  readonly onNotify?: (message: string, tone?: 'info' | 'success' | 'error') => void;
}

export const DetailInspector: React.FC<DetailInspectorProps> = ({
  detail,
  loading,
  saving,
  error,
  pathMode,
  showCloseButton = false,
  readonlyMode = false,
  hideCover = false,
  onClose,
  onSelectActor,
  onCopyText,
  onSaveMetadata,
  onCoverFilled,
  onOpenIntake,
  onPlayMedia,
  onToggleFavorite,
  onNotify,
}) => {
  const [editing, setEditing] = useState(false);
  const [metaLookupOpen, setMetaLookupOpen] = useState(false);
  const [activeCoverIdx, setActiveCoverIdx] = useState(0);
  const [pendingDownload, setPendingDownload] = useState<{
    readonly tool: DownloadTool;
    readonly magnet: MagnetItem;
  } | null>(null);
  const [downloading, setDownloading] = useState(false);
  const [titleDraft, setTitleDraft] = useState('');
  const [releaseDraft, setReleaseDraft] = useState('');
  const [makerDraft, setMakerDraft] = useState('');
  const [directorDraft, setDirectorDraft] = useState('');
  const [seriesDraft, setSeriesDraft] = useState('');
  const [actorsDraft, setActorsDraft] = useState('');
  const [notesDraft, setNotesDraft] = useState('');
  const [lockedDraft, setLockedDraft] = useState(false);

  const prevVideoIdRef = useRef<number | null>(null);
  const editingRef = useRef(false);

  useEffect(() => {
    editingRef.current = editing;
  }, [editing]);

  const resetDraftsFromDetail = useCallback((d: VideoDetailResponse | null) => {
    if (!d) return;
    setTitleDraft(d.video.title || '');
    setReleaseDraft(d.video.release_date || '');
    setMakerDraft(d.video.maker || '');
    setDirectorDraft(d.video.director || '');
    setSeriesDraft(d.video.series || '');
    setActorsDraft(d.actors.join('、'));
    setNotesDraft(d.video.notes || '');
    setLockedDraft(d.video.is_metadata_locked);
  }, []);

  useEffect(() => {
    const nextVid = detail?.video.video_id ?? null;
    if (nextVid !== prevVideoIdRef.current) {
      prevVideoIdRef.current = nextVid;
      editingRef.current = false;
      setEditing(false);
      setMetaLookupOpen(false);
      setActiveCoverIdx(0);
      setPendingDownload(null);
      setDownloading(false);
      resetDraftsFromDetail(detail);
      return;
    }
    // 同一部作品就地刷新（例如自動補齊封面）時，編輯中不重置模式與草稿
    if (!editingRef.current) {
      resetDraftsFromDetail(detail);
    }
  }, [detail, resetDraftsFromDetail]);

  useEffect(() => {
    if (!pendingDownload) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !downloading) {
        e.stopPropagation();
        setPendingDownload(null);
      }
    };
    window.addEventListener('keydown', onKeyDown, true);
    return () => window.removeEventListener('keydown', onKeyDown, true);
  }, [pendingDownload, downloading]);

  if (loading) {
    return (
      <div className="space-y-4 p-5">
        <div className="aspect-[3/2] animate-pulse rounded-theme-media bg-subtle dark:bg-subtle" />
        <div className="h-6 w-2/3 animate-pulse rounded-theme-pill bg-subtle dark:bg-subtle" />
        <div className="h-24 animate-pulse rounded-theme-card bg-subtle dark:bg-subtle" />
      </div>
    );
  }

  if (error) {
    return (
      <div className="p-6 text-center text-sm text-danger dark:text-danger">
        {error}
      </div>
    );
  }

  if (!detail) {
    return null;
  }

  const { video, actors, media_files, physical_locations, transitions, video_sources, magnets, aliases } =
    detail;
  const codeLabel = video.canonical_code || `#${video.video_id}`;
  const videoFiles = media_files.filter((f) => f.asset_type === 'video' && f.status === 'present');
  const coverFiles = media_files.filter(
    (f) => (f.asset_type === 'cover' || f.asset_type === 'fanart') && f.status === 'present'
  );
  const currentCover = coverFiles[activeCoverIdx] || coverFiles[0] || null;
  const webCover = video_sources.find((s) => s.cover_url)?.cover_url || null;
  const canShowDownload = !readonlyMode && videoFiles.length === 0;

  const handleConfirmDownload = async () => {
    if (!pendingDownload || downloading) return;
    setDownloading(true);
    try {
      const res = await submitMagnetDownload({
        tool: pendingDownload.tool,
        magnet_uri: pendingDownload.magnet.magnet_uri,
        video_id: video.video_id,
        code: codeLabel,
      });
      onNotify?.(res.message, 'success');
      setPendingDownload(null);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : '送出下載任務失敗';
      onNotify?.(msg, 'error');
    } finally {
      setDownloading(false);
    }
  };

  const isLtx =
    videoFiles.some((f) => f.is_ltx === 1) || magnets.some((m) => m.is_ltx === 1);
  const is4k =
    videoFiles.some((f) => f.is_4k === 1) || magnets.some((m) => m.is_4k === 1);
  const isChSub =
    videoFiles.some((f) => f.is_ch_sub === 1) || magnets.some((m) => m.has_ch_sub === 1);
  const isUncensored =
    videoFiles.some((f) => f.is_uncensored === 1) ||
    magnets.some((m) => m.is_uncensored === 1);

  const handleToggleLock = async () => {
    await onSaveMetadata({ is_metadata_locked: !video.is_metadata_locked });
  };

  const handleSubmitEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    const parsedActors = actorsDraft
      .split(/[、,，\n]+/)
      .map((s) => s.trim())
      .filter(Boolean);
    await onSaveMetadata({
      title: titleDraft,
      release_date: releaseDraft,
      maker: makerDraft,
      director: directorDraft,
      series: seriesDraft,
      notes: notesDraft,
      is_metadata_locked: lockedDraft,
      actors: parsedActors,
    });
    setEditing(false);
  };

  const handleSetPrimaryCover = async (fileId: number) => {
    await onSaveMetadata({ primary_cover_file_id: fileId });
  };

  const handleApplyMetadataCandidate = (cand: PilotMetadataCandidate) => {
    const filled: string[] = [];
    if (cand.title.trim()) {
      setTitleDraft(cand.title.trim());
      filled.push('標題');
    }
    if (cand.release_date.trim()) {
      setReleaseDraft(cand.release_date.trim());
      filled.push('發行日期');
    }
    if (cand.maker.trim()) {
      setMakerDraft(cand.maker.trim());
      filled.push('片商');
    }
    if (cand.director.trim()) {
      setDirectorDraft(cand.director.trim());
      filled.push('導演');
    }
    if (cand.series.trim()) {
      setSeriesDraft(cand.series.trim());
      filled.push('系列');
    }
    if (cand.actors.length > 0) {
      setActorsDraft(cand.actors.join('、'));
      filled.push('演員');
    }

    const shouldFillCover =
      !readonlyMode && coverFiles.length === 0 && Boolean(cand.cover_url);

    if (shouldFillCover && cand.cover_url) {
      const targetVideoId = video.video_id;
      const targetCoverUrl = cand.cover_url;
      onNotify?.(
        filled.length > 0
          ? `已帶入「${cand.source_label}」欄位（${filled.join('、')}），正在同步補齊本機封面…`
          : '正在同步補齊本機封面…',
        'info'
      );
      void fillVideoCoverFromUrl(targetVideoId, targetCoverUrl)
        .then((res) => {
          if (res.downloaded) {
            onCoverFilled?.(targetVideoId);
            onNotify?.('已同步補齊本機封面（不需存檔即已生效）', 'success');
          }
        })
        .catch((err: unknown) => {
          const msg = err instanceof Error ? err.message : '下載失敗';
          onNotify?.(`補齊本機封面失敗：${msg}`, 'error');
        });
      return;
    }

    if (filled.length > 0) {
      onNotify?.(
        `已帶入「${cand.source_label}」欄位（${filled.join('、')}），請確認後點擊「儲存變更」`,
        'info'
      );
    } else {
      onNotify?.('所選候選項目無非空欄位可帶入', 'info');
    }
  };

  return (
    <div className="flex h-full flex-col">
      {/* 頂部番號與控制列 */}
      <div className="sticky top-0 z-10 flex items-center justify-between gap-2 border-b border-hairline bg-surface/95 px-5 py-3.5 backdrop-blur-md dark:border-hairline dark:bg-surface/95">
        <div className="flex min-w-0 items-center gap-2">
          <button
            type="button"
            onClick={() => onCopyText(codeLabel, `已複製番號 ${codeLabel}`)}
            title="點擊複製番號"
            className="tactile-press inline-flex items-center gap-1.5 rounded-theme-pill border border-accent/40 bg-accent-soft px-3 py-1 font-mono text-xs font-semibold text-accent dark:border-accent/40 dark:bg-accent-soft dark:text-accent"
          >
            <span>{codeLabel}</span>
            <Copy className="h-3 w-3" />
          </button>

          {!readonlyMode ? (
            <button
              type="button"
              disabled={saving}
              onClick={handleToggleLock}
              title={
                video.is_metadata_locked
                  ? '已鎖定：自動爬蟲不會覆蓋主表 Metadata（點擊解鎖）'
                  : '未鎖定：點擊鎖定保護人工編輯的 Metadata'
              }
              className={`tactile-press inline-flex items-center gap-1 rounded-theme-pill border px-2.5 py-1 text-[11px] font-medium ${
                video.is_metadata_locked
                  ? 'border-stock/40 bg-stock-soft text-stock dark:border-stock/40 dark:bg-stock-soft dark:text-stock'
                  : 'border-hairline bg-subtle text-ink-muted hover:text-ink dark:border-hairline dark:bg-subtle dark:text-ink-muted'
              }`}
            >
              {video.is_metadata_locked ? (
                <>
                  <Lock className="h-3 w-3" />
                  <span>已鎖定</span>
                </>
              ) : (
                <>
                  <Unlock className="h-3 w-3" />
                  <span>未鎖定</span>
                </>
              )}
            </button>
          ) : (
            video.is_metadata_locked && (
              <span className="inline-flex items-center gap-1 rounded-theme-pill border border-stock/40 bg-stock-soft px-2.5 py-1 text-[11px] font-medium text-stock dark:border-stock/40 dark:bg-stock-soft dark:text-stock">
                <Lock className="h-3 w-3" />
                <span>已鎖定</span>
              </span>
            )
          )}

          {!readonlyMode && onToggleFavorite ? (
            <button
              type="button"
              onClick={() => onToggleFavorite(video.video_id, !video.is_favorite)}
              aria-pressed={Boolean(video.is_favorite)}
              title={video.is_favorite ? '點擊取消我的最愛' : '點擊加入我的最愛'}
              className={`tactile-press inline-flex items-center gap-1 rounded-theme-pill border px-2.5 py-1 text-[11px] font-medium ${
                video.is_favorite
                  ? 'border-gold/45 bg-gold-soft text-gold dark:border-gold/45 dark:bg-gold-soft dark:text-gold'
                  : 'border-hairline bg-subtle text-ink-muted hover:border-gold/50 hover:text-gold dark:border-hairline dark:bg-subtle dark:text-ink-muted dark:hover:text-gold'
              }`}
            >
              <Star className={`h-3 w-3 ${video.is_favorite ? 'fill-current' : ''}`} />
              <span>{video.is_favorite ? '已收藏' : '收藏'}</span>
            </button>
          ) : (
            video.is_favorite && (
              <span className="inline-flex items-center gap-1 rounded-theme-pill border border-gold/45 bg-gold-soft px-2.5 py-1 text-[11px] font-medium text-gold dark:border-gold/45 dark:bg-gold-soft dark:text-gold">
                <Star className="h-3 w-3 fill-current" />
                <span>已收藏</span>
              </span>
            )
          )}
        </div>

        <div className="flex items-center gap-1.5">
          {!readonlyMode && video.code_status === 'coded' && onOpenIntake && (
            <button
              type="button"
              onClick={() => onOpenIntake(video.video_id)}
              className="tactile-press inline-flex items-center gap-1 rounded-theme-pill border border-stock/45 bg-stock-soft px-2.5 py-1 text-xs font-semibold text-stock shadow-theme-btn hover:bg-stock/20 dark:border-stock/45 dark:bg-stock-soft dark:text-stock"
            >
              <FolderInput className="h-3.5 w-3.5" />
              <span>入庫</span>
            </button>
          )}
          {!readonlyMode && (
            <button
              type="button"
              onClick={() => {
                if (editing) {
                  resetDraftsFromDetail(detail);
                  setEditing(false);
                } else {
                  setEditing(true);
                }
              }}
              className="tactile-press inline-flex items-center gap-1 rounded-theme-pill border border-hairline bg-subtle px-2.5 py-1 text-xs font-medium text-ink shadow-theme-btn hover:border-accent/50 dark:border-hairline dark:bg-subtle dark:text-ink"
            >
              <Edit3 className="h-3.5 w-3.5" />
              <span>{editing ? '取消編輯' : '編輯'}</span>
            </button>
          )}
          {showCloseButton && onClose && (
            <button
              type="button"
              onClick={onClose}
              aria-label="關閉詳情面板"
              className="tactile-press flex h-8 w-8 items-center justify-center rounded-theme-pill border border-hairline bg-subtle text-ink-muted hover:text-ink dark:border-hairline dark:bg-subtle dark:text-ink-muted"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>

      {/* 可捲動詳情主內容 */}
      <div className="flex-1 space-y-5 overflow-y-auto p-5">
        {detail.merged_from_video_id !== null && (
          <div className="rounded-theme-input border border-gold/40 bg-gold-soft px-3 py-2 text-xs text-ink dark:border-gold/40 dark:bg-gold-soft dark:text-ink">
            原作品 ID #{detail.merged_from_video_id} 已合併至本作品（#{video.video_id}）。
          </div>
        )}

        {/* 主封面與多圖縮圖條（首頁雙欄關閉縮圖時同步隱藏） */}
        {!hideCover && (
        <div className="space-y-2.5">
          <div className="relative aspect-[3/2] w-full overflow-hidden rounded-theme-media border border-hairline bg-subtle dark:border-hairline dark:bg-subtle">
            <CoverImage
              coverFileId={currentCover ? currentCover.file_id : null}
              coverVer={currentCover?.cover_ver}
              webCoverUrl={webCover}
              canonicalCode={video.canonical_code}
              subtitle={currentCover?.root_code || null}
              width={960}
              alt={video.title || codeLabel}
              className="h-full w-full"
            />
            {!readonlyMode && currentCover && currentCover.is_primary === 0 && (
              <button
                type="button"
                disabled={saving}
                onClick={() => handleSetPrimaryCover(currentCover.file_id)}
                className="tactile-press absolute bottom-2.5 right-2.5 rounded-theme-pill bg-canvas/85 px-3 py-1 text-xs font-medium text-ink backdrop-blur-md hover:bg-accent hover:text-white dark:bg-canvas/85 dark:text-ink"
              >
                設為主封面
              </button>
            )}
          </div>

          {coverFiles.length > 1 && (
            <div className="no-scrollbar flex gap-2 overflow-x-auto pb-1">
              {coverFiles.map((cov, idx) => (
                <button
                  key={cov.file_id}
                  type="button"
                  onClick={() => setActiveCoverIdx(idx)}
                  className={`relative aspect-[3/2] w-20 shrink-0 overflow-hidden rounded-theme-media border transition-all ${
                    idx === activeCoverIdx
                      ? 'border-accent ring-2 ring-accent/40 dark:border-accent'
                      : 'border-hairline opacity-75 hover:opacity-100 dark:border-hairline'
                  }`}
                >
                  <CoverImage
                    coverFileId={cov.file_id}
                    coverVer={cov.cover_ver}
                    canonicalCode={video.canonical_code}
                    width={200}
                    alt={cov.filename}
                    className="h-full w-full"
                  />
                </button>
              ))}
            </div>
          )}
        </div>
        )}

        {/* 標題與徽章 / 或內嵌編輯表單 */}
        {editing ? (
          <form
            onSubmit={handleSubmitEdit}
            className="space-y-3 rounded-theme-card border border-accent/40 bg-subtle/60 p-4 dark:border-accent/40 dark:bg-subtle/60"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-xs font-semibold text-accent dark:text-accent">
                編輯作品元數據（儲存後自動同步 FTS5 搜尋索引）
              </div>
              {!readonlyMode && (
                <button
                  type="button"
                  onClick={() => setMetaLookupOpen(true)}
                  className="tactile-press inline-flex items-center gap-1 rounded-theme-pill border border-accent/45 bg-accent-soft px-2.5 py-1 text-[11px] font-semibold text-accent shadow-theme-btn hover:bg-accent hover:text-white dark:border-accent/45 dark:bg-accent-soft dark:text-accent dark:hover:text-canvas"
                >
                  <Sparkles className="h-3 w-3" />
                  <span>資料補齊</span>
                </button>
              )}
            </div>
            <label className="block space-y-1 text-xs">
              <span className="text-ink-muted dark:text-ink-muted">作品標題</span>
              <input
                type="text"
                value={titleDraft}
                onChange={(e) => setTitleDraft(e.target.value)}
                className="w-full rounded-theme-input border border-hairline bg-surface px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none dark:border-hairline dark:bg-surface dark:text-ink"
              />
            </label>
            <div className="grid grid-cols-2 gap-2.5">
              <label className="block space-y-1 text-xs">
                <span className="text-ink-muted dark:text-ink-muted">發行日期</span>
                <input
                  type="text"
                  placeholder="YYYY-MM-DD"
                  value={releaseDraft}
                  onChange={(e) => setReleaseDraft(e.target.value)}
                  className="w-full rounded-theme-input border border-hairline bg-surface px-3 py-1.5 font-mono text-xs text-ink focus:border-accent focus:outline-none dark:border-hairline dark:bg-surface dark:text-ink"
                />
              </label>
              <label className="block space-y-1 text-xs">
                <span className="text-ink-muted dark:text-ink-muted">片商 (Maker)</span>
                <input
                  type="text"
                  value={makerDraft}
                  onChange={(e) => setMakerDraft(e.target.value)}
                  className="w-full rounded-theme-input border border-hairline bg-surface px-3 py-1.5 text-xs text-ink focus:border-accent focus:outline-none dark:border-hairline dark:bg-surface dark:text-ink"
                />
              </label>
              <label className="block space-y-1 text-xs">
                <span className="text-ink-muted dark:text-ink-muted">導演 (Director)</span>
                <input
                  type="text"
                  value={directorDraft}
                  onChange={(e) => setDirectorDraft(e.target.value)}
                  className="w-full rounded-theme-input border border-hairline bg-surface px-3 py-1.5 text-xs text-ink focus:border-accent focus:outline-none dark:border-hairline dark:bg-surface dark:text-ink"
                />
              </label>
              <label className="block space-y-1 text-xs">
                <span className="text-ink-muted dark:text-ink-muted">系列 (Series)</span>
                <input
                  type="text"
                  value={seriesDraft}
                  onChange={(e) => setSeriesDraft(e.target.value)}
                  className="w-full rounded-theme-input border border-hairline bg-surface px-3 py-1.5 text-xs text-ink focus:border-accent focus:outline-none dark:border-hairline dark:bg-surface dark:text-ink"
                />
              </label>
            </div>
            <label className="block space-y-1 text-xs">
              <span className="text-ink-muted dark:text-ink-muted">演員（以頓號「、」或逗號分隔）</span>
              <input
                type="text"
                value={actorsDraft}
                onChange={(e) => setActorsDraft(e.target.value)}
                className="w-full rounded-theme-input border border-hairline bg-surface px-3 py-1.5 text-xs text-ink focus:border-accent focus:outline-none dark:border-hairline dark:bg-surface dark:text-ink"
              />
            </label>
            <label className="block space-y-1 text-xs">
              <span className="text-ink-muted dark:text-ink-muted">備註</span>
              <textarea
                rows={2}
                value={notesDraft}
                onChange={(e) => setNotesDraft(e.target.value)}
                className="w-full rounded-theme-input border border-hairline bg-surface px-3 py-1.5 text-xs text-ink focus:border-accent focus:outline-none dark:border-hairline dark:bg-surface dark:text-ink"
              />
            </label>
            <label className="flex items-center gap-2 text-xs text-ink dark:text-ink">
              <input
                type="checkbox"
                checked={lockedDraft}
                onChange={(e) => setLockedDraft(e.target.checked)}
                className="rounded border-hairline accent-accent"
              />
              <span>鎖定元數據（防止自動爬蟲覆蓋人工修改）</span>
            </label>
            <div className="flex justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={() => {
                  resetDraftsFromDetail(detail);
                  setEditing(false);
                }}
                className="rounded-theme-pill border border-hairline bg-surface px-3 py-1.5 text-xs font-medium text-ink-muted dark:border-hairline dark:bg-surface dark:text-ink-muted"
              >
                取消
              </button>
              <button
                type="submit"
                disabled={saving}
                className="tactile-press inline-flex items-center gap-1 rounded-theme-pill bg-accent px-4 py-1.5 text-xs font-semibold text-white shadow-theme-btn disabled:opacity-50 dark:bg-accent dark:text-canvas"
              >
                <Save className="h-3.5 w-3.5" />
                <span>{saving ? '儲存中…' : '儲存變更'}</span>
              </button>
            </div>
          </form>
        ) : (
          <div className="space-y-3">
            <VideoBadges
              hasNasStock={videoFiles.length > 0}
              hasMagnet={magnets.length > 0}
              isLtx={isLtx}
              is4k={is4k}
              isChSub={isChSub}
              isUncensored={isUncensored}
              isLocked={video.is_metadata_locked}
              magnetCount={magnets.length}
            />
            <h2 className="font-display text-lg font-bold leading-snug text-ink dark:text-ink sm:text-xl">
              {video.title || `（尚未補完標題 · ${codeLabel}）`}
            </h2>
            {actors.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {actors.map((name) => (
                  <button
                    key={name}
                    type="button"
                    onClick={() => onSelectActor(name)}
                    className="tactile-press rounded-theme-pill border border-hairline bg-subtle px-2.5 py-1 text-xs font-medium text-ink hover:border-accent hover:text-accent dark:border-hairline dark:bg-subtle dark:text-ink dark:hover:text-accent"
                  >
                    {name}
                  </button>
                ))}
              </div>
            )}

            {/* 技術元數據格表 */}
            <dl className="grid grid-cols-2 gap-x-4 gap-y-2 rounded-theme-card border border-hairline bg-subtle/50 p-3.5 text-xs dark:border-hairline dark:bg-subtle/50">
              <div>
                <dt className="text-ink-muted dark:text-ink-muted">發行日期</dt>
                <dd className="mt-0.5 font-mono font-medium text-ink dark:text-ink">
                  {video.release_date || '-'}
                </dd>
              </div>
              <div>
                <dt className="text-ink-muted dark:text-ink-muted">片商 (Maker)</dt>
                <dd className="mt-0.5 font-medium text-ink dark:text-ink">
                  {video.maker || '-'}
                </dd>
              </div>
              <div>
                <dt className="text-ink-muted dark:text-ink-muted">導演 (Director)</dt>
                <dd className="mt-0.5 font-medium text-ink dark:text-ink">
                  {video.director || '-'}
                </dd>
              </div>
              <div>
                <dt className="text-ink-muted dark:text-ink-muted">系列 / 來源</dt>
                <dd className="mt-0.5 font-medium text-ink dark:text-ink">
                  {formatSeriesBilingual(video.series, video.series_zh) || video.metadata_source || '-'}
                </dd>
              </div>
              {aliases.length > 1 && (
                <div className="col-span-2 border-t border-hairline/70 pt-2 dark:border-hairline/70">
                  <dt className="text-ink-muted dark:text-ink-muted">檢索別名</dt>
                  <dd className="mt-1 flex flex-wrap gap-1">
                    {aliases.map((a) => (
                      <span
                        key={a.alias_id}
                        className="rounded-theme-pill bg-surface px-2 py-0.5 font-mono text-[11px] text-ink-muted dark:bg-surface dark:text-ink-muted"
                      >
                        {a.alias_code}
                      </span>
                    ))}
                  </dd>
                </div>
              )}
              {video.notes && (
                <div className="col-span-2 border-t border-hairline/70 pt-2 dark:border-hairline/70">
                  <dt className="text-ink-muted dark:text-ink-muted">人工備註</dt>
                  <dd className="mt-0.5 whitespace-pre-wrap text-ink dark:text-ink">
                    {video.notes}
                  </dd>
                </div>
              )}
            </dl>
          </div>
        )}

        {/* NAS 現役實體影片檔 */}
        <section className="space-y-2.5">
          <div className="flex items-center justify-between">
            <h3 className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-ink-muted dark:text-ink-muted">
              <HardDrive className="h-3.5 w-3.5 text-stock dark:text-stock" />
              NAS 實體影片庫存（{videoFiles.length}）
            </h3>
            <span className="font-mono text-[11px] text-ink-muted dark:text-ink-muted">
              目前路徑格式：{pathMode.toUpperCase()}
            </span>
          </div>

          {videoFiles.length === 0 ? (
            <div className="rounded-theme-card border border-dashed border-hairline p-4 text-center text-xs text-ink-muted dark:border-hairline dark:text-ink-muted">
              目前 NAS 尚無此作品的現役影片檔。
            </div>
          ) : (
            <div className="space-y-2">
              {videoFiles.map((f) => {
                const displayPath = f.paths[pathMode] || f.paths.linux || f.relative_path;
                const isRootOffline = f.root_mounted === false;
                return (
                  <div
                    key={f.file_id}
                    className="rounded-theme-card border border-hairline bg-subtle/60 p-3 dark:border-hairline dark:bg-subtle/60"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span
                          className={
                            isRootOffline
                              ? 'rounded-theme-pill bg-surface px-2 py-0.5 font-mono text-[11px] font-semibold text-ink-muted dark:bg-surface dark:text-ink-muted'
                              : 'rounded-theme-pill bg-stock-soft px-2 py-0.5 font-mono text-[11px] font-semibold text-stock dark:bg-stock-soft dark:text-stock'
                          }
                          title={isRootOffline ? '目標儲存庫目前離線' : undefined}
                        >
                          {f.root_code}
                          {isRootOffline ? '（離線）' : ''}
                        </span>
                        <span className="font-mono text-xs font-medium tabular-nums text-ink dark:text-ink">
                          {formatBytes(f.size_bytes)}
                        </span>
                        {f.part_label && (
                          <span className="rounded-theme-pill bg-surface px-1.5 py-0.5 font-mono text-[10px] text-ink-muted dark:bg-surface dark:text-ink-muted">
                            PART {f.part_label}
                          </span>
                        )}
                        {f.is_ltx === 1 && (
                          <span className="rounded-theme-pill bg-ltx-soft px-1.5 py-0.5 font-mono text-[10px] font-semibold text-ltx dark:bg-ltx-soft dark:text-ltx">
                            _LTX
                          </span>
                        )}
                        {f.is_4k === 1 && (
                          <span className="rounded-theme-pill bg-accent-soft px-1.5 py-0.5 font-mono text-[10px] font-semibold text-accent dark:bg-accent-soft dark:text-accent">
                            4K
                          </span>
                        )}
                        {f.is_ch_sub === 1 && (
                          <span className="rounded-theme-pill bg-gold-soft px-1.5 py-0.5 text-[10px] font-medium text-gold dark:bg-gold-soft dark:text-gold">
                            中字 _C
                          </span>
                        )}
                      </div>
                      <div className="flex shrink-0 items-center gap-1.5">
                        {!readonlyMode && onPlayMedia && (
                          <button
                            type="button"
                            disabled={isRootOffline}
                            title={isRootOffline ? '目標儲存庫目前離線，無法播放' : '線上播放'}
                            onClick={() => {
                              if (isRootOffline) return;
                              onPlayMedia({
                                file_id: f.file_id,
                                video_id: video.video_id,
                                canonical_code: video.canonical_code,
                                filename: f.filename,
                              });
                            }}
                            className={
                              isRootOffline
                                ? 'inline-flex shrink-0 cursor-not-allowed items-center gap-1 rounded-theme-pill border border-hairline bg-subtle px-2.5 py-1 text-[11px] font-semibold text-ink-muted opacity-60 dark:border-hairline dark:bg-subtle dark:text-ink-muted'
                                : 'tactile-press inline-flex shrink-0 items-center gap-1 rounded-theme-pill bg-accent px-2.5 py-1 text-[11px] font-semibold text-white shadow-theme-btn hover:bg-accent-deep dark:bg-accent dark:text-canvas dark:hover:bg-accent-deep'
                            }
                          >
                            <Play className="h-3 w-3 fill-current" />
                            <span>播放</span>
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => onCopyText(displayPath, '已複製 NAS 路徑')}
                          className="tactile-press inline-flex shrink-0 items-center gap-1 rounded-theme-pill border border-hairline bg-surface px-2.5 py-1 text-[11px] font-medium text-ink shadow-theme-btn hover:border-stock dark:border-hairline dark:bg-surface dark:text-ink"
                        >
                          <Copy className="h-3 w-3" />
                          <span>複製</span>
                        </button>
                      </div>
                    </div>
                    {!readonlyMode && f.stream_info && (
                      <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                        {f.stream_info.probe_status === 'ok' ? (
                          <span className="rounded-theme-pill bg-surface px-2 py-0.5 font-mono text-[10px] text-ink-muted dark:bg-surface dark:text-ink-muted">
                            {[
                              f.stream_info.height
                                ? f.stream_info.height >= 2100
                                  ? '4K'
                                  : `${f.stream_info.height}p`
                                : null,
                              f.stream_info.video_codec?.toUpperCase() || null,
                              f.stream_info.audio_codec?.toUpperCase() || null,
                              f.stream_info.duration_sec
                                ? `${Math.floor(f.stream_info.duration_sec / 60)}m`
                                : null,
                            ]
                              .filter(Boolean)
                              .join(' · ')}
                          </span>
                        ) : (
                          <span className="rounded-theme-pill bg-danger-soft px-2 py-0.5 text-[10px] font-medium text-danger dark:bg-danger-soft dark:text-danger">
                            不支援串流
                          </span>
                        )}
                      </div>
                    )}
                    <div className="mt-2 break-all font-mono text-[11px] leading-relaxed text-ink-muted dark:text-ink-muted">
                      {displayPath}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        {/* 精選磁力連結 */}
        <section className="space-y-2.5">
          <div className="flex items-center justify-between">
            <h3 className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-ink-muted dark:text-ink-muted">
              <Magnet className="h-3.5 w-3.5 text-magnet dark:text-magnet" />
              磁力連結
            </h3>
          </div>

          {magnets.length === 0 ? (
            <div className="rounded-theme-card border border-dashed border-hairline p-4 text-center text-xs text-ink-muted dark:border-hairline dark:text-ink-muted">
              尚無收錄磁力連結。
            </div>
          ) : (
            <div className="space-y-2">
              {magnets.map((m) => (
                <div
                  key={m.info_hash}
                  className={`rounded-theme-card border p-3 transition-all ${
                    m.is_best_choice === 1
                      ? 'border-magnet/50 bg-magnet-soft/55 dark:border-magnet/50 dark:bg-magnet-soft/45'
                      : 'border-hairline bg-subtle/50 dark:border-hairline dark:bg-subtle/50'
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      {m.is_best_choice === 1 && (
                        <span className="inline-flex items-center gap-0.5 rounded-theme-pill bg-magnet px-2 py-0.5 text-[10px] font-semibold text-white dark:bg-magnet dark:text-canvas">
                          <Check className="h-2.5 w-2.5" />
                          最佳推薦
                        </span>
                      )}
                      {m.is_ltx === 1 && (
                        <span className="rounded-theme-pill bg-ltx-soft px-2 py-0.5 font-mono text-[10px] font-semibold text-ltx dark:bg-ltx-soft dark:text-ltx">
                          _LTX 清晰無碼
                        </span>
                      )}
                      {m.is_4k === 1 && (
                        <span className="rounded-theme-pill bg-accent-soft px-2 py-0.5 font-mono text-[10px] font-semibold text-accent dark:bg-accent-soft dark:text-accent">
                          4K
                        </span>
                      )}
                      {m.has_ch_sub === 1 && (
                        <span className="rounded-theme-pill bg-gold-soft px-2 py-0.5 text-[10px] font-medium text-gold dark:bg-gold-soft dark:text-gold">
                          中字 _C
                        </span>
                      )}
                      <span className="font-mono text-xs font-semibold tabular-nums text-ink dark:text-ink">
                        {m.size_text && m.size_text !== '-' ? m.size_text : formatBytes(m.size_bytes)}
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      {canShowDownload && (
                        <>
                          <button
                            type="button"
                            onClick={() => setPendingDownload({ tool: 'aria2', magnet: m })}
                            className="tactile-press inline-flex shrink-0 items-center gap-1 rounded-theme-pill border border-accent/45 bg-accent-soft px-2.5 py-1 text-[11px] font-semibold text-accent shadow-theme-btn hover:bg-accent hover:text-white dark:border-accent/45 dark:bg-accent-soft dark:text-accent dark:hover:bg-accent dark:hover:text-canvas"
                          >
                            <Download className="h-3 w-3" />
                            <span>Aria2 下載</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => setPendingDownload({ tool: '115lite', magnet: m })}
                            className="tactile-press inline-flex shrink-0 items-center gap-1 rounded-theme-pill border border-stock/45 bg-stock-soft px-2.5 py-1 text-[11px] font-semibold text-stock shadow-theme-btn hover:bg-stock hover:text-white dark:border-stock/45 dark:bg-stock-soft dark:text-stock dark:hover:bg-stock dark:hover:text-canvas"
                          >
                            <CloudDownload className="h-3 w-3" />
                            <span>115lite 下載</span>
                          </button>
                        </>
                      )}
                      <button
                        type="button"
                        onClick={() => onCopyText(m.magnet_uri, '已複製磁力連結')}
                        className="tactile-press inline-flex shrink-0 items-center gap-1 rounded-theme-pill bg-magnet px-3 py-1 text-[11px] font-semibold text-white shadow-theme-btn hover:opacity-90 dark:bg-magnet dark:text-canvas"
                      >
                        <Copy className="h-3 w-3" />
                        <span>複製磁力</span>
                      </button>
                    </div>
                  </div>
                  <div className="mt-1.5 break-all font-mono text-[11px] text-ink-muted dark:text-ink-muted">
                    {m.dn || m.info_hash}
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* 網路來源與評分 */}
        {video_sources.length > 0 && (
          <section className="space-y-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-ink-muted dark:text-ink-muted">
              來源與評分紀錄（{video_sources.length}）
            </h3>
            <div className="space-y-1.5">
              {video_sources.map((src) => (
                <div
                  key={src.source}
                  className="flex items-center justify-between gap-2 rounded-theme-input border border-hairline bg-subtle/40 px-3 py-2 text-xs dark:border-hairline dark:bg-subtle/40"
                >
                  <div className="min-w-0">
                    <span className="font-mono font-semibold uppercase text-ink dark:text-ink">
                      {src.source}
                    </span>
                    {src.query_note && (
                      <span className="ml-2 text-ink-muted dark:text-ink-muted">
                        {src.query_note}
                      </span>
                    )}
                  </div>
                  <div className="flex shrink-0 items-center gap-2 font-mono tabular-nums">
                    {src.rating != null && (
                      <span className="inline-flex items-center gap-0.5 font-semibold text-gold dark:text-gold">
                        <Star className="h-3 w-3 fill-current" />
                        {src.rating.toFixed(2)}
                        {src.votes ? ` (${src.votes})` : ''}
                      </span>
                    )}
                    {src.source_url && (
                      <a
                        href={src.source_url}
                        target="_blank"
                        rel="noreferrer"
                        className="text-accent hover:underline dark:text-accent"
                        aria-label={`開啟 ${src.source} 原始連結`}
                      >
                        <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </section>
        )}

        {/* 全歷程搬移時間軸與歷史實體位置（Append-Only Provenance） */}
        <section className="space-y-2.5">
          <h3 className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-ink-muted dark:text-ink-muted">
            <History className="h-3.5 w-3.5 text-ltx dark:text-ltx" />
            實體位置與遷移履歷（{physical_locations.length} 位置 · {transitions.length} 變遷）
          </h3>

          {transitions.length > 0 && (
            <ol className="space-y-2 border-l-2 border-hairline pl-3.5 dark:border-hairline">
              {transitions.slice(0, 12).map((tr) => (
                <li key={tr.transition_id} className="relative text-xs">
                  <span className="absolute -left-[21px] top-1.5 h-2.5 w-2.5 rounded-full border-2 border-surface bg-accent dark:border-surface dark:bg-accent" />
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="rounded-theme-pill bg-accent-soft px-2 py-0.5 text-[10px] font-semibold text-accent dark:bg-accent-soft dark:text-accent">
                      {ACTION_LABELS[tr.action] || tr.action}
                    </span>
                    <span className="font-mono text-[11px] text-ink-muted dark:text-ink-muted">
                      {tr.occurred_at}
                    </span>
                    {tr.batch_id && (
                      <span className="font-mono text-[10px] text-ink-muted/80 dark:text-ink-muted/80">
                        {tr.batch_id}
                      </span>
                    )}
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-1 break-all font-mono text-[11px] text-ink-muted dark:text-ink-muted">
                    {tr.from_relative_path && (
                      <span>
                        [{tr.from_root_code}] {tr.from_relative_path}
                      </span>
                    )}
                    {tr.from_relative_path && tr.to_relative_path && (
                      <ArrowRight className="inline h-3 w-3 shrink-0 text-accent" />
                    )}
                    {tr.to_relative_path && (
                      <span className="text-ink dark:text-ink">
                        [{tr.to_root_code}] {tr.to_relative_path}
                      </span>
                    )}
                  </div>
                </li>
              ))}
            </ol>
          )}

          {physical_locations.length > 0 && (
            <details className="rounded-theme-card border border-hairline bg-subtle/40 p-3 text-xs dark:border-hairline dark:bg-subtle/40">
              <summary className="cursor-pointer font-medium text-ink dark:text-ink">
                展開全部實體位置留痕清單（{physical_locations.length} 筆）
              </summary>
              <div className="mt-2.5 space-y-2">
                {physical_locations.slice(0, 30).map((loc) => {
                  const pStr = loc.paths[pathMode] || loc.paths.linux || loc.relative_path;
                  return (
                    <div
                      key={loc.location_id}
                      className="flex items-start justify-between gap-2 border-t border-hairline/60 pt-2 dark:border-hairline/60"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span
                            className={`rounded-theme-pill px-1.5 py-0.5 text-[10px] font-medium ${
                              loc.location_state === 'active'
                                ? 'bg-stock-soft text-stock dark:bg-stock-soft dark:text-stock'
                                : 'bg-surface text-ink-muted dark:bg-surface dark:text-ink-muted'
                            }`}
                          >
                            {LOCATION_STATE_LABELS[loc.location_state] || loc.location_state}
                          </span>
                          <span className="font-mono text-[10px] text-ink-muted dark:text-ink-muted">
                            {loc.root_code} · {loc.location_type}
                          </span>
                        </div>
                        <div className="mt-1 break-all font-mono text-[11px] text-ink-muted dark:text-ink-muted">
                          {pStr}
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => onCopyText(pStr, '已複製歷史路徑')}
                        aria-label="複製位置路徑"
                        className="rounded-theme-pill p-1 text-ink-muted hover:text-ink dark:text-ink-muted dark:hover:text-ink"
                      >
                        <Copy className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  );
                })}
              </div>
            </details>
          )}
        </section>
      </div>

      {/* 下載二次確認視窗（僅非唯讀＋無庫存磁力觸發） */}
      {pendingDownload && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="確認送出下載任務"
          className="fixed inset-0 z-50 flex items-center justify-center bg-canvas/65 p-4 backdrop-blur-sm dark:bg-canvas/80"
          onClick={() => {
            if (!downloading) setPendingDownload(null);
          }}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-md space-y-4 rounded-theme-card border border-hairline bg-surface p-5 text-ink shadow-2xl dark:border-hairline dark:bg-surface dark:text-ink"
          >
            <div className="flex items-start justify-between gap-3">
              <div className="space-y-0.5">
                <h4 className="font-display text-base font-semibold text-ink dark:text-ink">
                  確認送出下載任務
                </h4>
                <p className="text-xs text-ink-muted dark:text-ink-muted">
                  此作品目前無 NAS 在庫紀錄，請確認以下資訊後送出。
                </p>
              </div>
              <button
                type="button"
                disabled={downloading}
                onClick={() => setPendingDownload(null)}
                aria-label="關閉確認視窗"
                className="flex h-7 w-7 shrink-0 items-center justify-center rounded-theme-pill border border-hairline bg-subtle text-ink-muted hover:text-ink disabled:opacity-50 dark:border-hairline dark:bg-subtle dark:text-ink-muted dark:hover:text-ink"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>

            <dl className="space-y-2 rounded-theme-input border border-hairline bg-subtle/60 p-3.5 text-xs dark:border-hairline dark:bg-subtle/60">
              <div className="flex items-center justify-between gap-2">
                <dt className="text-ink-muted dark:text-ink-muted">下載方式</dt>
                <dd className="font-semibold text-accent dark:text-accent">
                  {pendingDownload.tool === 'aria2' ? 'Aria2 下載' : '115lite 下載'}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-2">
                <dt className="text-ink-muted dark:text-ink-muted">番號</dt>
                <dd className="font-mono font-semibold text-ink dark:text-ink">{codeLabel}</dd>
              </div>
              <div className="flex items-center justify-between gap-2">
                <dt className="text-ink-muted dark:text-ink-muted">檔案大小</dt>
                <dd className="font-mono font-semibold tabular-nums text-ink dark:text-ink">
                  {pendingDownload.magnet.size_text && pendingDownload.magnet.size_text !== '-'
                    ? pendingDownload.magnet.size_text
                    : formatBytes(pendingDownload.magnet.size_bytes)}
                </dd>
              </div>
              <div className="border-t border-hairline/70 pt-2 dark:border-hairline/70">
                <dt className="text-ink-muted dark:text-ink-muted">磁力名稱</dt>
                <dd
                  title={pendingDownload.magnet.dn || pendingDownload.magnet.info_hash}
                  className="mt-1 line-clamp-2 break-all font-mono text-[11px] leading-relaxed text-ink dark:text-ink"
                >
                  {truncateMagnetName(
                    pendingDownload.magnet.dn || pendingDownload.magnet.info_hash,
                    64
                  )}
                </dd>
              </div>
            </dl>

            <div className="flex items-center justify-end gap-2">
              <button
                type="button"
                disabled={downloading}
                onClick={() => setPendingDownload(null)}
                className="tactile-press rounded-theme-pill border border-hairline bg-subtle px-4 py-1.5 text-xs font-medium text-ink shadow-theme-btn hover:border-accent/50 disabled:opacity-50 dark:border-hairline dark:bg-subtle dark:text-ink"
              >
                放棄
              </button>
              <button
                type="button"
                disabled={downloading}
                onClick={handleConfirmDownload}
                className="tactile-press inline-flex items-center gap-1.5 rounded-theme-pill bg-accent px-4 py-1.5 text-xs font-semibold text-white shadow-theme-btn hover:opacity-90 disabled:opacity-60 dark:bg-accent dark:text-canvas"
              >
                {pendingDownload.tool === 'aria2' ? (
                  <Download className="h-3.5 w-3.5" />
                ) : (
                  <CloudDownload className="h-3.5 w-3.5" />
                )}
                <span>{downloading ? '送出中…' : '下載'}</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {!readonlyMode && (
        <MetadataLookupModal
          open={metaLookupOpen}
          initialCode={video.canonical_code || ''}
          onClose={() => setMetaLookupOpen(false)}
          onApply={handleApplyMetadataCandidate}
        />
      )}
    </div>
  );
};

export default DetailInspector;
