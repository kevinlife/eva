export type ColorMode = 'light' | 'dark';
export type PathMode = 'linux' | 'smb_unc' | 'macos_smb';
export type LayoutMode = 'auto' | 'grid' | 'list';
export type ViewportProfile = 'mobile' | 'foldable' | 'desktop';
export type StockFilter = 'all' | 'review' | 'in_stock' | 'magnet_only' | 'both' | 'none';
export type SortField = 'release' | 'rating' | 'size' | 'updated' | 'code';
export type SortDirection = 'asc' | 'desc';
export type SortOption =
  | 'release_desc'
  | 'release_asc'
  | 'updated_desc'
  | 'updated_asc'
  | 'code_asc'
  | 'code_desc'
  | 'size_desc'
  | 'size_asc'
  | 'rating_desc'
  | 'rating_asc';

export interface RenderedPaths {
  readonly linux: string | null;
  readonly smb_unc: string | null;
  readonly macos_smb: string | null;
}

export interface MagnetItem {
  readonly info_hash: string;
  readonly video_id: number;
  readonly magnet_uri: string;
  readonly dn: string | null;
  readonly size_text: string | null;
  readonly size_bytes: number;
  readonly is_4k: number;
  readonly is_ltx: number;
  readonly has_ch_sub: number;
  readonly is_uncensored: number;
  readonly is_best_choice?: number;
  readonly first_seen_at?: string;
  readonly last_seen_at?: string;
  readonly sources?: readonly string[];
}

export interface VideoCardItem {
  readonly video_id: number;
  readonly code_status: 'coded' | 'unidentified' | 'uncoded';
  readonly canonical_code: string | null;
  readonly title: string;
  readonly release_date: string | null;
  readonly maker: string | null;
  readonly director: string | null;
  readonly series: string | null;
  readonly is_metadata_locked: boolean;
  readonly is_favorite?: boolean;
  readonly updated_at: string | null;
  readonly actors: readonly string[];
  readonly has_nas_stock: boolean;
  readonly nas_video_count: number;
  readonly nas_cover_count: number;
  readonly nas_total_bytes: number;
  readonly nas_roots: readonly string[];
  readonly nas_has_4k: boolean;
  readonly nas_has_ch_sub: boolean;
  readonly nas_has_uncensored: boolean;
  readonly nas_has_ltx: boolean;
  readonly primary_cover_file_id: number | null;
  readonly primary_cover_ver?: string | null;
  readonly primary_video_paths: RenderedPaths | null;
  readonly primary_video_filename: string | null;
  readonly web_cover_url: string | null;
  readonly max_rating: number | null;
  readonly max_votes: number | null;
  readonly sources: readonly string[];
  readonly has_magnet: boolean;
  readonly magnet_count: number;
  readonly mag_has_ltx: boolean;
  readonly mag_has_4k: boolean;
  readonly mag_has_ch_sub: boolean;
  readonly mag_has_uncensored: boolean;
  readonly best_magnet: MagnetItem | null;
  readonly total_location_count: number;
  readonly historical_location_count: number;
  readonly transition_count: number;
}

export interface SearchResponse {
  readonly items: readonly VideoCardItem[];
  readonly total: number;
  readonly page: number;
  readonly page_size: number;
  readonly total_pages: number;
  readonly elapsed_ms: number;
  readonly series_zh?: string | null;
}

export interface SearchQueryParams {
  readonly q: string;
  readonly date_from: string;
  readonly date_to: string;
  readonly stock: StockFilter;
  readonly root_code: string;
  readonly is_ch_sub: boolean;
  readonly is_4k: boolean;
  readonly is_uncensored: boolean;
  readonly is_ltx: boolean;
  readonly multi_file: boolean;
  readonly code_only: boolean;
  readonly has_cover: boolean;
  readonly is_favorite: boolean;
  readonly is_locked: boolean;
  readonly code_prefix: string;
  readonly actor: string;
  readonly maker: string;
  readonly series: string;
  readonly series_zh?: string | null;
  readonly sort: SortOption;
  readonly page: number;
  readonly page_size: number;
}

export interface MediaFileItem {
  readonly file_id: number;
  readonly video_id: number;
  readonly asset_type: string;
  readonly storage_root_id: number;
  readonly root_code: string;
  readonly root_display_name: string;
  readonly relative_path: string;
  readonly filename: string;
  readonly ext: string | null;
  readonly size_bytes: number | null;
  readonly sha256: string | null;
  readonly quick_hash: string | null;
  readonly is_primary: number;
  readonly is_4k: number;
  readonly is_ch_sub: number;
  readonly is_uncensored: number;
  readonly is_ltx: number;
  readonly part_label: string | null;
  readonly status: string;
  readonly first_seen_at: string | null;
  readonly last_seen_at: string | null;
  readonly cover_ver?: string | null;
  readonly root_mounted?: boolean | null;
  readonly stream_info?: MediaStreamInfo | null;
  readonly paths: RenderedPaths;
}

export type PlayerEngine = 'xgplayer' | 'native';
export type StreamQuality = 'original' | '720p' | '480p';
export type StreamStrategy =
  | 'direct'
  | 'remux_hls'
  | 'transcode_gpu_hls'
  | 'transcode_cpu_hls'
  | 'unsupported';

export interface MediaStreamInfo {
  readonly file_id: number;
  readonly size_bytes?: number | null;
  readonly mtime_ns?: number | null;
  readonly container_format?: string | null;
  readonly duration_sec?: number | null;
  readonly bitrate_kbps?: number | null;
  readonly width?: number | null;
  readonly height?: number | null;
  readonly video_codec?: string | null;
  readonly video_profile?: string | null;
  readonly pix_fmt?: string | null;
  readonly fps?: number | null;
  readonly audio_codec?: string | null;
  readonly audio_channels?: number | null;
  readonly audio_sample_rate?: number | null;
  readonly play_strategy?: StreamStrategy | null;
  readonly probe_status?: string;
  readonly probe_error?: string | null;
  readonly probed_at?: string | null;
}

export interface PlaySessionResponse {
  readonly playable: boolean;
  readonly file_id: number;
  readonly video_id: number;
  readonly canonical_code: string | null;
  readonly filename: string;
  readonly strategy: StreamStrategy;
  readonly mode_label: string;
  readonly quality?: StreamQuality;
  readonly start_sec?: number;
  readonly cache_hit: boolean;
  readonly stream_url: string | null;
  readonly session_id: string | null;
  readonly mime_type: string | null;
  readonly reason: string | null;
  readonly log_file: string | null;
  readonly stream_info: MediaStreamInfo | null;
}

export interface PlayMediaTarget {
  readonly file_id: number;
  readonly video_id: number;
  readonly canonical_code: string | null;
  readonly filename: string;
}

export interface PhysicalLocationItem {
  readonly location_id: number;
  readonly video_id: number;
  readonly file_id: number | null;
  readonly location_type: 'file' | 'folder';
  readonly asset_type: string | null;
  readonly root_code: string;
  readonly root_display_name: string;
  readonly relative_path: string;
  readonly location_state: string;
  readonly size_bytes: number | null;
  readonly evidence_source: string | null;
  readonly first_seen_at: string | null;
  readonly last_seen_at: string | null;
  readonly departed_at: string | null;
  readonly note: string | null;
  readonly paths: RenderedPaths;
}

export interface TransitionItem {
  readonly transition_id: number;
  readonly video_id: number;
  readonly granularity: string;
  readonly action: string;
  readonly batch_id: string | null;
  readonly sha256: string | null;
  readonly occurred_at: string;
  readonly note: string | null;
  readonly from_root_code: string | null;
  readonly from_relative_path: string | null;
  readonly from_paths: RenderedPaths | null;
  readonly to_root_code: string | null;
  readonly to_relative_path: string | null;
  readonly to_paths: RenderedPaths | null;
}

export interface VideoSourceItem {
  readonly source: string;
  readonly source_key: string | null;
  readonly source_url: string | null;
  readonly rating: number | null;
  readonly votes: number | null;
  readonly title: string | null;
  readonly release_date: string | null;
  readonly cover_url: string | null;
  readonly query_note: string | null;
  readonly last_seen_at: string | null;
}

export interface VideoAliasItem {
  readonly alias_id: number;
  readonly alias_code: string;
  readonly normalized_alias: string;
  readonly alias_type: string;
  readonly source: string | null;
}

export interface VideoDetailResponse {
  readonly video: {
    readonly video_id: number;
    readonly code_status: 'coded' | 'unidentified' | 'uncoded';
    readonly canonical_code: string | null;
    readonly title: string;
    readonly original_title: string | null;
    readonly release_date: string | null;
    readonly director: string | null;
    readonly maker: string | null;
    readonly series: string | null;
    readonly series_zh?: string | null;
    readonly notes: string | null;
    readonly metadata_source: string | null;
    readonly is_metadata_locked: boolean;
    readonly is_favorite?: boolean;
    readonly favorited_at?: string | null;
    readonly created_at: string | null;
    readonly updated_at: string | null;
  };
  readonly merged_from_video_id: number | null;
  readonly aliases: readonly VideoAliasItem[];
  readonly actors: readonly string[];
  readonly media_files: readonly MediaFileItem[];
  readonly physical_locations: readonly PhysicalLocationItem[];
  readonly transitions: readonly TransitionItem[];
  readonly video_sources: readonly VideoSourceItem[];
  readonly magnets: readonly MagnetItem[];
  readonly merges: readonly Record<string, unknown>[];
}

export interface SetVideoFavoriteResponse {
  readonly ok: boolean;
  readonly video_id: number;
  readonly is_favorite: boolean;
  readonly favorited_at: string | null;
}

export interface VideoPatchPayload {
  readonly title?: string;
  readonly release_date?: string;
  readonly director?: string;
  readonly maker?: string;
  readonly series?: string;
  readonly notes?: string;
  readonly is_metadata_locked?: boolean;
  readonly code_status?: 'unidentified' | 'uncoded';
  readonly actors?: readonly string[];
  readonly primary_cover_file_id?: number;
}

export interface OverviewStatsResponse {
  readonly counts: {
    readonly total_videos: number;
    readonly coded_videos: number;
    readonly unidentified_videos: number;
    readonly uncoded_videos: number;
    readonly code_only_videos: number;
    readonly locked_videos: number;
    readonly in_stock_videos: number;
    readonly nas_video_files: number;
    readonly nas_cover_files: number;
    readonly nas_total_bytes: number;
    readonly with_magnet_videos: number;
    readonly total_magnets: number;
    readonly ltx_magnets: number;
    readonly ch_sub_videos: number;
    readonly total_actors: number;
    readonly total_locations: number;
    readonly active_locations: number;
    readonly historical_locations: number;
    readonly total_transitions: number;
    readonly untranslated_series?: number;
  };
  readonly storage_roots: readonly {
    readonly root_id: number;
    readonly root_code: string;
    readonly display_name: string;
    readonly nas_linux_path: string;
    readonly smb_unc_path: string | null;
    readonly macos_smb_path: string | null;
    readonly is_active: number;
    readonly is_legacy: number;
    readonly mounted: boolean;
    readonly real_mounted?: boolean;
    readonly simulated?: boolean;
    readonly present_files: number;
    readonly present_videos: number;
    readonly notes: string | null;
  }[];
  readonly mount_checked_at?: string | null;
  readonly recent_runs: readonly {
    readonly run_id: number;
    readonly runner_type: string;
    readonly target: string | null;
    readonly started_at: string;
    readonly finished_at: string | null;
    readonly status: string;
    readonly items_scanned: number;
    readonly items_added: number;
    readonly items_updated: number;
    readonly items_moved: number;
    readonly error_count: number;
  }[];
  readonly db_size_bytes: number;
  readonly last_backup?: {
    readonly created_at: string;
    readonly filename: string;
    readonly size_bytes: number;
  } | null;
}

export interface TranslateSeriesItem {
  readonly series_name: string;
  readonly name_zh: string | null;
  readonly provider: string | null;
}

export interface TranslateSeriesResponse {
  readonly missing_total: number;
  readonly attempted: number;
  readonly translated: number;
  readonly failed: number;
  readonly dry_run: boolean;
  readonly remaining_untranslated: number;
  readonly items: readonly TranslateSeriesItem[];
}

export interface HotFacetItem {
  readonly label: string;
  readonly label_zh?: string | null;
  readonly video_count: number;
}

export interface HotFacetsResponse {
  readonly query: string;
  readonly limit: number;
  readonly actors: readonly HotFacetItem[];
  readonly makers: readonly HotFacetItem[];
  readonly series: readonly HotFacetItem[];
  readonly prefixes: readonly HotFacetItem[];
}

export interface HealthResponse {
  readonly status: string;
  readonly app: string;
  readonly db: string;
  readonly db_exists: boolean;
  readonly readonly?: boolean;
  readonly downloaders?: {
    readonly aria2: boolean;
    readonly lite115: boolean;
  };
}

export type DownloadTool = 'aria2' | '115lite';

export interface DownloadSubmitPayload {
  readonly tool: DownloadTool;
  readonly magnet_uri: string;
  readonly video_id?: number;
  readonly code?: string;
}

export interface DownloadSubmitResponse {
  readonly ok: boolean;
  readonly tool: DownloadTool;
  readonly gid?: string;
  readonly save_dir_id?: string;
  readonly message: string;
}

export interface TopActorItem {
  readonly actor_id: number;
  readonly canonical_name: string;
  readonly video_count: number;
}

export interface IntakeFileInfo {
  readonly rel_path: string;
  readonly name: string;
  readonly size_bytes: number;
  readonly asset_type: string;
  readonly category: 'move_nas' | 'move_cover' | 'skip_junk';
}

export interface IntakeCandidate {
  readonly source_rel_path: string;
  readonly kind: 'directory' | 'file';
  readonly display_name: string;
  readonly has_incomplete: boolean;
  readonly incomplete_files: readonly string[];
  readonly nas_files: readonly IntakeFileInfo[];
  readonly cover_files: readonly IntakeFileInfo[];
  readonly junk_files: readonly IntakeFileInfo[];
  readonly move_file_count: number;
  readonly move_total_bytes: number;
}

export interface IntakePreviewResponse {
  readonly video_id: number;
  readonly canonical_code: string;
  readonly title: string;
  readonly inbox_dir: string;
  readonly inbox_exists: boolean;
  readonly inbox_error: string | null;
  readonly target_root_code: string;
  readonly target_dir_rel: string;
  readonly target_db_path: string | null;
  readonly target_mounted: boolean;
  readonly cover_target_dir_rel: string;
  readonly has_existing_cover: boolean;
  readonly web_cover_url: string | null;
  readonly candidates: readonly IntakeCandidate[];
}

export type TransferJobStatus = 'queued' | 'running' | 'completed' | 'failed' | 'interrupted';

export interface TransferJobFileDetail {
  readonly action: string;
  readonly source_rel: string;
  readonly dest_root_code?: string;
  readonly dest_rel?: string;
  readonly size_bytes: number;
  readonly move_mode?: string;
  readonly sha256?: string | null;
  readonly duration_sec?: number;
  readonly reason?: string;
}

export interface TransferJobItem {
  readonly job_id: number;
  readonly job_type: string;
  readonly video_id: number | null;
  readonly canonical_code: string;
  readonly source_paths: readonly string[];
  readonly target_root_code: string;
  readonly target_dir_rel: string;
  readonly cleanup_source: boolean;
  readonly status: TransferJobStatus;
  readonly phase: string | null;
  readonly total_files: number;
  readonly completed_files: number;
  readonly total_bytes: number;
  readonly transferred_bytes: number;
  readonly progress_pct: number;
  readonly current_file: string | null;
  readonly speed_mbps: number | null;
  readonly duration_sec: number | null;
  readonly cover_action: string | null;
  readonly result_summary: string | null;
  readonly error_message: string | null;
  readonly files_detail: readonly TransferJobFileDetail[];
  readonly created_at: string;
  readonly started_at: string | null;
  readonly finished_at: string | null;
}

export interface TransferJobsListResponse {
  readonly items: readonly TransferJobItem[];
  readonly total: number;
  readonly page: number;
  readonly page_size: number;
  readonly total_pages: number;
  readonly active_count: number;
}

export type PilotSearchMode = 'code' | 'actor' | 'topnew' | 'tophot';
export type PilotDbStatus = 'new' | 'in_db' | 'in_stock';

export interface PilotMetadataCandidate {
  readonly candidate_id: string;
  readonly source_key: string;
  readonly source_label: string;
  readonly canonical_code: string;
  readonly title: string;
  readonly release_date: string;
  readonly maker: string;
  readonly director: string;
  readonly series: string;
  readonly series_zh?: string | null;
  readonly actors: readonly string[];
  readonly rating: number | null;
  readonly votes: number | null;
  readonly cover_url: string | null;
  readonly source_url: string | null;
}

export interface PilotMetadataLookupResponse {
  readonly query_code: string;
  readonly elapsed_ms: number;
  readonly total: number;
  readonly candidates: readonly PilotMetadataCandidate[];
}

export interface FillVideoCoverResponse {
  readonly ok: boolean;
  readonly video_id: number;
  readonly downloaded: boolean;
  readonly skipped: boolean;
  readonly reason?: string;
  readonly file_id?: number;
  readonly relative_path?: string;
  readonly cover_url?: string;
}

export interface PilotSearchItem {
  readonly canonical_code: string;
  readonly raw_code: string;
  readonly title: string;
  readonly original_title: string | null;
  readonly release_date: string | null;
  readonly actors: readonly string[];
  readonly director: string | null;
  readonly maker: string | null;
  readonly series: string | null;
  readonly rating: number | null;
  readonly votes: number | null;
  readonly cover_url: string | null;
  readonly source_url: string | null;
  readonly source: string;
  readonly query_note: string | null;
  readonly magnets_loaded: boolean;
  readonly magnet_count: number;
  readonly has_ltx: boolean;
  readonly has_4k: boolean;
  readonly has_ch_sub: boolean;
  readonly has_uncensored: boolean;
  readonly magnets: readonly Record<string, unknown>[];
  readonly db_status: PilotDbStatus;
  readonly existing_video_id: number | null;
  readonly existing_magnet_count: number;
  readonly existing_has_cover: boolean;
  readonly existing_is_locked: boolean;
}

export interface PilotSearchResponse {
  readonly mode: PilotSearchMode;
  readonly query: string;
  readonly elapsed_ms: number;
  readonly total: number;
  readonly errors: readonly string[];
  readonly items: readonly PilotSearchItem[];
}

export interface PilotImportItemResult {
  readonly canonical_code: string;
  readonly video_id?: number;
  readonly action: 'created' | 'updated' | 'failed';
  readonly magnets_count?: number;
  readonly cover_downloaded?: boolean;
  readonly cover_note?: string | null;
  readonly error?: string;
}

export interface PilotImportTaskResponse {
  readonly task_id: string;
  readonly status: 'running' | 'completed' | 'failed';
  readonly total_items: number;
  readonly completed_items: number;
  readonly created_count: number;
  readonly updated_count: number;
  readonly failed_count: number;
  readonly magnets_total: number;
  readonly covers_downloaded: number;
  readonly current_code: string | null;
  readonly download_cover: boolean;
  readonly results: readonly PilotImportItemResult[];
  readonly started_at: string;
  readonly finished_at: string | null;
  readonly error?: string;
}
