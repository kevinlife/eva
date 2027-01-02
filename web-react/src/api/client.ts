import type {
  DownloadSubmitPayload,
  DownloadSubmitResponse,
  FillVideoCoverResponse,
  HealthResponse,
  HotFacetsResponse,
  IntakePreviewResponse,
  OverviewStatsResponse,
  PilotImportTaskResponse,
  PilotMetadataLookupResponse,
  PilotSearchItem,
  PilotSearchMode,
  PilotSearchResponse,
  PlaySessionResponse,
  SearchQueryParams,
  SearchResponse,
  SetVideoFavoriteResponse,
  StreamQuality,
  TopActorItem,
  TransferJobItem,
  TransferJobsListResponse,
  TranslateSeriesResponse,
  VideoDetailResponse,
  VideoPatchPayload,
} from '../types/eva';

const API_BASE = '';

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(`${API_BASE}${url}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers || {}),
    },
    ...init,
  });
  const text = await resp.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      throw new Error(`伺服器回應格式錯誤（HTTP ${resp.status}）`);
    }
  }
  if (!resp.ok) {
    const errMsg =
      parsed && typeof parsed === 'object' && 'error' in parsed
        ? String((parsed as { error: unknown }).error)
        : `請求失敗（HTTP ${resp.status}）`;
    throw new Error(errMsg);
  }
  return parsed as T;
}

export function buildThumbUrl(fileId: number, width = 480, version?: string | null): string {
  const qs = version ? `w=${width}&v=${encodeURIComponent(version)}` : `w=${width}`;
  return `${API_BASE}/api/media/${fileId}/thumb?${qs}`;
}

export function fetchHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>('/api/health');
}

export function fetchOverviewStats(): Promise<OverviewStatsResponse> {
  return requestJson<OverviewStatsResponse>('/api/stats/overview');
}

export function fetchTopActors(q = '', limit = 24): Promise<{ readonly items: readonly TopActorItem[] }> {
  const params = new URLSearchParams();
  if (q.trim()) params.set('q', q.trim());
  params.set('limit', String(limit));
  return requestJson(`/api/actors/top?${params.toString()}`);
}

export function fetchHotFacets(q = '', limit = 60): Promise<HotFacetsResponse> {
  const params = new URLSearchParams();
  if (q.trim()) params.set('q', q.trim());
  params.set('limit', String(limit));
  return requestJson<HotFacetsResponse>(`/api/ops/hot-facets?${params.toString()}`);
}

export function searchVideos(query: SearchQueryParams): Promise<SearchResponse> {
  const params = new URLSearchParams();
  if (query.q.trim()) params.set('q', query.q.trim());
  if (query.date_from) params.set('date_from', query.date_from);
  if (query.date_to) params.set('date_to', query.date_to);
  if (query.stock && query.stock !== 'all') params.set('stock', query.stock);
  if (query.root_code) params.set('root_code', query.root_code);
  if (query.is_ch_sub) params.set('is_ch_sub', '1');
  if (query.is_4k) params.set('is_4k', '1');
  if (query.is_uncensored) params.set('is_uncensored', '1');
  if (query.is_ltx) params.set('is_ltx', '1');
  if (query.multi_file) params.set('multi_file', '1');
  if (query.code_only) params.set('code_only', '1');
  if (query.has_cover) params.set('has_cover', '1');
  if (query.is_favorite) params.set('is_favorite', '1');
  if (query.is_locked) params.set('is_locked', '1');
  if (query.code_prefix.trim()) params.set('code_prefix', query.code_prefix.trim());
  if (query.actor.trim()) params.set('actor', query.actor.trim());
  if (query.maker.trim()) params.set('maker', query.maker.trim());
  if (query.series.trim()) params.set('series', query.series.trim());
  params.set('sort', query.sort);
  params.set('page', String(query.page));
  params.set('page_size', String(query.page_size));
  return requestJson<SearchResponse>(`/api/search?${params.toString()}`);
}

export function fetchVideoDetail(videoId: number): Promise<VideoDetailResponse> {
  return requestJson<VideoDetailResponse>(`/api/videos/${videoId}`);
}

export function patchVideo(
  videoId: number,
  payload: VideoPatchPayload
): Promise<VideoDetailResponse> {
  return requestJson<VideoDetailResponse>(`/api/videos/${videoId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  });
}

export function setVideoFavorite(
  videoId: number,
  isFavorite: boolean
): Promise<SetVideoFavoriteResponse> {
  return requestJson<SetVideoFavoriteResponse>(`/api/videos/${videoId}/favorite`, {
    method: 'POST',
    body: JSON.stringify({ is_favorite: isFavorite }),
  });
}

export function triggerDbBackup(): Promise<{
  readonly backup_path: string;
  readonly filename: string;
  readonly size_bytes: number;
  readonly created_at: string;
}> {
  return requestJson('/api/ops/backup', { method: 'POST', body: '{}' });
}

export function refreshMountStatus(): Promise<OverviewStatsResponse> {
  return requestJson<OverviewStatsResponse>('/api/ops/mounts/refresh', {
    method: 'POST',
    body: '{}',
  });
}

export function simulateMountStatus(
  rootCode: string,
  online: boolean | null
): Promise<OverviewStatsResponse> {
  return requestJson<OverviewStatsResponse>('/api/ops/mounts/simulate', {
    method: 'POST',
    body: JSON.stringify({ root_code: rootCode, online }),
  });
}

export function triggerTranslateMissingSeries(
  limit?: number
): Promise<TranslateSeriesResponse> {
  return requestJson<TranslateSeriesResponse>('/api/ops/series/translate', {
    method: 'POST',
    body: JSON.stringify(limit && limit > 0 ? { limit } : {}),
  });
}

export function submitMagnetDownload(
  payload: DownloadSubmitPayload
): Promise<DownloadSubmitResponse> {
  return requestJson<DownloadSubmitResponse>('/api/downloads/submit', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function fetchIntakePreview(videoId: number): Promise<IntakePreviewResponse> {
  return requestJson<IntakePreviewResponse>(`/api/videos/${videoId}/intake-preview`);
}

export function submitVideoIntake(
  videoId: number,
  payload: { readonly source_rel_paths: readonly string[]; readonly cleanup_source: boolean }
): Promise<TransferJobItem> {
  return requestJson<TransferJobItem>(`/api/videos/${videoId}/intake`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function fetchTransferJobs(params?: {
  readonly q?: string;
  readonly status?: string;
  readonly target_root?: string;
  readonly page?: number;
  readonly page_size?: number;
}): Promise<TransferJobsListResponse> {
  const qs = new URLSearchParams();
  if (params?.q?.trim()) qs.set('q', params.q.trim());
  if (params?.status && params.status !== 'all') qs.set('status', params.status);
  if (params?.target_root && params.target_root !== 'all') qs.set('target_root', params.target_root);
  qs.set('page', String(params?.page ?? 1));
  qs.set('page_size', String(params?.page_size ?? 20));
  return requestJson<TransferJobsListResponse>(`/api/jobs?${qs.toString()}`);
}

export function fetchTransferJob(jobId: number): Promise<TransferJobItem> {
  return requestJson<TransferJobItem>(`/api/jobs/${jobId}`);
}

export function buildPilotCoverProxyUrl(url: string): string {
  return `${API_BASE}/api/pilot/cover-proxy?url=${encodeURIComponent(url)}`;
}

export function searchPilotOnline(payload: {
  readonly mode: PilotSearchMode;
  readonly query?: string;
  readonly limit?: number;
}): Promise<PilotSearchResponse> {
  return requestJson<PilotSearchResponse>('/api/pilot/search', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function lookupPilotMetadata(code: string): Promise<PilotMetadataLookupResponse> {
  return requestJson<PilotMetadataLookupResponse>('/api/pilot/metadata-lookup', {
    method: 'POST',
    body: JSON.stringify({ code: code.trim() }),
  });
}

export function fillVideoCoverFromUrl(
  videoId: number,
  coverUrl: string
): Promise<FillVideoCoverResponse> {
  return requestJson<FillVideoCoverResponse>(`/api/videos/${videoId}/cover-from-url`, {
    method: 'POST',
    body: JSON.stringify({ cover_url: coverUrl.trim() }),
  });
}

export function startPilotImport(payload: {
  readonly items: readonly PilotSearchItem[];
  readonly download_cover: boolean;
}): Promise<PilotImportTaskResponse> {
  return requestJson<PilotImportTaskResponse>('/api/pilot/import', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function fetchPilotImportStatus(taskId: string): Promise<PilotImportTaskResponse> {
  return requestJson<PilotImportTaskResponse>(`/api/pilot/import/${encodeURIComponent(taskId)}`);
}

export function createPlaySession(
  fileId: number,
  options?:
    | boolean
    | {
        readonly forceReprobe?: boolean;
        readonly quality?: StreamQuality;
        readonly startSec?: number;
      }
): Promise<PlaySessionResponse> {
  const payload =
    typeof options === 'boolean'
      ? { force_reprobe: options, quality: 'original' as StreamQuality, start_sec: 0 }
      : {
          force_reprobe: Boolean(options?.forceReprobe),
          quality: options?.quality ?? 'original',
          start_sec: Number(options?.startSec ?? 0),
        };
  return requestJson<PlaySessionResponse>(`/api/media/${fileId}/play-session`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function heartbeatPlaySession(sessionId: string): Promise<{
  readonly ok: boolean;
  readonly session_id: string;
  readonly running: boolean;
  readonly strategy: string;
}> {
  return requestJson(`/api/stream/${encodeURIComponent(sessionId)}/heartbeat`, {
    method: 'POST',
    body: '{}',
  });
}

export function closePlaySession(sessionId: string): Promise<void> {
  return fetch(`${API_BASE}/api/stream/${encodeURIComponent(sessionId)}`, {
    method: 'DELETE',
    keepalive: true,
  })
    .then(() => undefined)
    .catch(() => undefined);
}
