import type {
  DownloadSubmitPayload,
  DownloadSubmitResponse,
  HealthResponse,
  IntakePreviewResponse,
  LocationLookupResponse,
  OverviewStatsResponse,
  PilotImportTaskResponse,
  PilotMetadataLookupResponse,
  PilotSearchItem,
  PilotSearchMode,
  PilotSearchResponse,
  PromotePreviewResponse,
  ScannerStatusResponse,
  SearchQueryParams,
  SearchResponse,
  TopActorItem,
  TransferJobItem,
  TransferJobsListResponse,
  TriageStatus,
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
  if (query.code_prefix.trim()) params.set('code_prefix', query.code_prefix.trim());
  if (query.actor.trim()) params.set('actor', query.actor.trim());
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

export function lookupLocations(q: string, limit = 50): Promise<LocationLookupResponse> {
  const params = new URLSearchParams({ q: q.trim(), limit: String(limit) });
  return requestJson<LocationLookupResponse>(`/api/locations/lookup?${params.toString()}`);
}

export function fetchTriageList(
  status: TriageStatus,
  page = 1,
  pageSize = 24
): Promise<SearchResponse> {
  const params = new URLSearchParams({
    status,
    page: String(page),
    page_size: String(pageSize),
  });
  return requestJson<SearchResponse>(`/api/triage?${params.toString()}`);
}

export function fetchPromotePreview(
  videoId: number,
  code: string
): Promise<PromotePreviewResponse> {
  const params = new URLSearchParams({ code: code.trim() });
  return requestJson<PromotePreviewResponse>(
    `/api/triage/${videoId}/promote-preview?${params.toString()}`
  );
}

export function executePromote(
  videoId: number,
  payload: { readonly code: string; readonly perform_disk_move: boolean; readonly note?: string }
): Promise<{
  readonly target_video_id: number;
  readonly canonical_code: string;
  readonly merged: boolean;
  readonly batch_id: string;
}> {
  return requestJson(`/api/triage/${videoId}/promote`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function runCollectUncoded(payload: {
  readonly dry_run: boolean;
  readonly perform_disk_move: boolean;
}): Promise<{
  readonly dry_run: boolean;
  readonly planned_count: number;
  readonly batch_id: string | null;
}> {
  return requestJson('/api/triage/collect-uncoded', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function fetchScannerStatus(): Promise<ScannerStatusResponse> {
  return requestJson<ScannerStatusResponse>('/api/scanner/status');
}

export function triggerNasScan(payload: {
  readonly dry_run: boolean;
  readonly compute_quick_hash_on_backfill: boolean;
  readonly sync?: boolean;
}): Promise<{ readonly status: string; readonly started_at: string }> {
  return requestJson('/api/scanner/run', {
    method: 'POST',
    body: JSON.stringify(payload),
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
