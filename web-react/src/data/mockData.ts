import type {
  PathMode,
  SortDirection,
  SortField,
  SortOption,
  StockFilter,
  TriageStatus,
} from '../types/eva';

export const APP_BRAND = {
  title: '小姐姐狂想曲',
  subtitleHealing: '靜謐私人影音典藏檢索',
  heroDescription:
    '整合 NAS 多儲存池實體庫存、冷熱分離封面、歷史搬移軌跡與 _LTX 優先磁力檢索，支援毫秒級番號／演員／路徑反查。',
  footerTagline: '小姐姐狂想曲 · Project Eva SQLite WAL + FTS5 Trigram',
} as const;

export interface NavItemConfig {
  readonly to: string;
  readonly label: string;
  readonly shortLabel: string;
  readonly icon: 'search' | 'ops';
}

export const NAV_ITEMS: readonly NavItemConfig[] = [
  { to: '/', label: '影片檢索', shortLabel: '檢索', icon: 'search' },
  { to: '/ops', label: '系統維運', shortLabel: '系統維運', icon: 'ops' },
];

export const PATH_MODE_OPTIONS: readonly {
  readonly id: PathMode;
  readonly label: string;
}[] = [
  { id: 'smb_unc', label: 'SMB' },
  { id: 'linux', label: 'Linux' },
  { id: 'macos_smb', label: 'macOS' },
];

export const STOCK_FILTER_OPTIONS: readonly {
  readonly id: StockFilter;
  readonly label: string;
}[] = [
  { id: 'all', label: '全部作品' },
  { id: 'review', label: '審查' },
  { id: 'in_stock', label: 'NAS 在庫' },
  { id: 'magnet_only', label: '僅磁力' },
  { id: 'both', label: '在庫＋磁力' },
  { id: 'none', label: '無庫存紀錄' },
];

export const SORT_FIELD_OPTIONS: readonly {
  readonly id: SortField;
  readonly label: string;
  readonly defaultDir: SortDirection;
  readonly descHint: string;
  readonly ascHint: string;
}[] = [
  { id: 'release', label: '發行日期', defaultDir: 'desc', descHint: '新到舊', ascHint: '舊到新' },
  { id: 'rating', label: '評分', defaultDir: 'desc', descHint: '高到低', ascHint: '低到高' },
  { id: 'size', label: '檔案容量', defaultDir: 'desc', descHint: '大到小', ascHint: '小到大' },
  { id: 'updated', label: '更新時間', defaultDir: 'desc', descHint: '新到舊', ascHint: '舊到新' },
  { id: 'code', label: '番號', defaultDir: 'asc', descHint: 'Z 到 A', ascHint: 'A 到 Z' },
];

export const SORT_OPTIONS: readonly {
  readonly id: SortOption;
  readonly label: string;
}[] = [
  { id: 'release_desc', label: '發行日期（新到舊）' },
  { id: 'release_asc', label: '發行日期（舊到新）' },
  { id: 'rating_desc', label: '評分最高優先' },
  { id: 'rating_asc', label: '評分最低優先' },
  { id: 'size_desc', label: '檔案容量最大' },
  { id: 'size_asc', label: '檔案容量最小' },
  { id: 'updated_desc', label: '最近更新優先' },
  { id: 'updated_asc', label: '最早更新優先' },
  { id: 'code_asc', label: '番號字典序（A-Z）' },
  { id: 'code_desc', label: '番號字典序（Z-A）' },
];

export const TRIAGE_TABS: readonly {
  readonly id: TriageStatus;
  readonly label: string;
  readonly hint: string;
}[] = [
  {
    id: 'unidentified',
    label: '待識別作品',
    hint: '尚未辨識出標準番號的影片，可點擊「轉正」歸檔或合併至既有番號。',
  },
  {
    id: 'uncoded',
    label: '確認無番號',
    hint: '已由人工確認無正式番號，集中收錄於 JCD_AVS/!/ 區域。',
  },
  {
    id: 'code_only',
    label: '缺片名待補完',
    hint: '已有番號但尚缺標題 Metadata 的作品，可人工編輯鎖定或執行 CLI enrich 補完。',
  },
];

export const ACTION_LABELS: Readonly<Record<string, string>> = {
  initial_import: '初次入庫',
  move: '路徑搬移',
  rename: '檔名更名',
  uncoded_collect: '無番號集中',
  identify_promote: '識別轉正',
  detected_move: '掃描偵測搬移',
  copy_duplicate: '重複複製',
  delete: '移出／刪除',
  restore: '檔案復原',
};

export const LOCATION_STATE_LABELS: Readonly<Record<string, string>> = {
  active: '現役在庫',
  moved_out: '已遷出歷史',
  missing: '掃描遺失',
  deleted: '已刪除留痕',
  historical_only: '僅歷史軌跡',
};

export const SEARCH_PLACEHOLDERS = {
  catalog: '搜尋番號、演員、片名、片商，或貼上舊路徑反查…（按 / 聚焦）',
  lookup: '貼上 Linux / SMB 舊路徑、資料夾名或檔名片段（如 PSE、CACHEDEV3、ABP-003）…',
  promoteCode: '輸入標準番號（如 SNOS-535、ABP-003）',
} as const;

export const EMPTY_MESSAGES = {
  noResults: '找不到符合條件的典藏作品，請嘗試調整搜尋詞或清除篩選條件。',
  selectForSplit: '請從左側清單點選一部作品，右側將即時顯示封面、實體位置履歷與 _LTX 優先磁力連結。',
  lookupIdle: '輸入任意歷史路徑片段即可毫秒反查該檔案目前在 NAS 的最新落腳處與對應作品。',
  lookupEmpty: '查無匹配的歷史或現役實體路徑紀錄。',
  triageEmpty: '太棒了！此分類目前沒有待處理項目。',
} as const;

export function formatBytes(bytes: number | null | undefined): string {
  const n = Number(bytes || 0);
  if (!Number.isFinite(n) || n <= 0) return '-';
  const tb = 1024 ** 4;
  const gb = 1024 ** 3;
  const mb = 1024 ** 2;
  if (n >= tb) return `${(n / tb).toFixed(2)} TB`;
  if (n >= gb) return `${(n / gb).toFixed(2)} GB`;
  if (n >= mb) return `${(n / mb).toFixed(1)} MB`;
  if (n >= 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${Math.round(n)} B`;
}

export function formatNumber(n: number | null | undefined): string {
  return Number(n || 0).toLocaleString('zh-Hant-TW');
}

export function looksLikePath(input: string): boolean {
  const s = input.trim();
  if (!s) return false;
  return (
    s.includes('/') ||
    s.includes('\\') ||
    /CACHEDEV/i.test(s) ||
    /Arzon\/_D/i.test(s) ||
    /^(PSE|CSD|JCD|AVS)[/\\]/i.test(s)
  );
}
