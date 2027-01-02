# 更新日誌

本專案的所有重要變更都將記錄於此檔案。

本檔案格式基於 [Keep a Changelog](https://keepachangelog.com/zh-TW/1.1.0/)，且本專案遵循[語意化版本](https://semver.org/lang/zh-TW/)規範。

## [未發布]

## [2.6.0] - 2027-01-03

### 新增

- **線上播放器三段節流畫質切換（`原畫 | 720p | 480p`）與續播支援**：
  - 於 `VideoPlayerModal` 底部資訊列右側新增與右上角引擎開關同款之分段膠囊 **`原畫 | 720p | 480p`**（每次開啟新影片預設為 **`原畫`**，不寫入 `localStorage`），自動偵測來源高度防升頻（低於 `720p`／`480p` 之選項自動反灰停用）。
  - 擴充 `POST /api/media/<id>/play-session` 支援 `quality`（`original`／`720p`／`480p`，非法值回傳 `400 Bad Request`）與 `start_sec`（續播秒數驗證與邊界夾值），切換畫質時先釋放舊 FFmpeg 會話再從當前播放秒數續播（FFmpeg 輸入端 `-ss` 快速定位；切回原畫直出時自動跳轉至對應秒數），且不覆寫 `media_streams` 中的原畫快取策略。
  - 降畫質轉碼採 VBR 碼率封頂（`720p`：視訊 `2000k`／上限 `2600k`、音訊 `128k`；`480p`：視訊 `900k`／上限 `1200k`、音訊 `96k`），優先使用 Intel GPU `scale_vaapi`＋`h264_vaapi -rc_mode VBR` 硬體縮放與編碼，失敗時自動降級 `libx264` VBV 軟編。
  - 頂部策略標籤動態反映檔位（如 `GPU 轉碼 · 720p`），底部資訊列於 HLS 續播時標註 `自 MM:SS 續播`；若降畫質啟動失敗，錯誤卡片額外提供「改回原畫」快速回復按鈕。

## [2.5.0] - 2027-01-02

### 新增

- **線上播放器即時遙測膠囊與「詳細串流統計」浮卡（Stats for Nerds）**：
  - 於 `VideoPlayerModal` 頂部編碼摘要右側（桌面與平板寬螢幕）常駐可點擊等寬遙測膠囊（`tabular-nums`），每秒即時顯示 **`Bitrate · FPS · 緩衝 Xs`**（出現掉幀時自動以警示色附加 `· 掉幀 N`）；暫停或尚未取樣時自動平滑回退顯示來源 `bitrate_kbps`／`fps`。
  - 行動端與 Pixel Fold 外屏底部資訊列同步提供精簡切換按鈕，點擊任一膠囊即於播放視口左上角展開／收合毛玻璃 **「詳細串流統計」浮卡**，對照顯示即時／來源碼率（Chromium 解碼位元計數優先，`hls.js` `FRAG_LOADED` 備援）、即時／來源幀率、掉幀數與掉幀率、緩衝秒數與 HLS 下載頻寬（`MB/s`）、原始／播放解析度、視訊編碼／Profile／`pix_fmt`、音訊編碼／聲道／取樣率、容器與檔案大小，以及串流模式／播放器引擎／快取命中狀態。
  - 無須修改後端 API 或資料庫 Schema，沿用既有 `media_streams` 快取欄位。

## [2.4.0] - 2027-01-02

### 新增

- **「我的最愛」單人收藏功能**：
  - `videos` 資料表新增 `is_favorite` 與 `favorited_at` 欄位及部分索引 `idx_videos_favorite`（`ensure_video_favorite_columns` 於非唯讀啟動／寫入時自動 `ALTER TABLE` 遷移，舊版與唯讀快照安全降級）。
  - 新增 `POST /api/videos/<id>/favorite`（唯讀模式強制 `403 Forbidden`）：切換收藏狀態**不動 `videos.updated_at`**、不重算 FTS5、不受 `is_metadata_locked` 阻擋。
  - 首頁網格／清單／行動端／Pixel Fold 雙欄卡片的標題左側新增獨立可點擊星星按鈕（防誤觸 `stopPropagation()`、樂觀更新與失敗回滾；於「我的最愛」篩選下取消星星會暫留畫面以防手滑）；詳情頁頂部工具列新增一鍵 `收藏 / 已收藏` 膠囊（免進編輯模式）。唯讀模式下已收藏作品僅顯示靜態實心星與標籤。
- **新增「`★ 我的最愛`」與「`🔒 已鎖定`」篩選膠囊**：
  - `GET /api/search` 新增 `is_favorite=1` 與 `is_locked=1` 篩選條件（唯讀模式保留可用）。
  - 當位於預設「審查」篩選下點選「`★ 我的最愛`」或「`🔒 已鎖定`」時，自動將 `stock` 切換為「全部作品」，避免誤過濾掉在庫作品或舊片。

## [2.3.1] - 2027-01-02

### 變更

- **「系統總覽」操作列版面統一**（僅非唯讀模式顯示）：將「補齊未翻譯系列」與「線上備份（含上次備份時間）」由頂部標題列右側移至「線上播放器引擎」下方，統一改採同規格水平橫條（左為圖標、標題與狀態說明，右為 `bg-surface` 白底細框按鈕），解決備份時間緊貼翻譯按鈕的語意混淆並改善行動裝置折行體驗。

## [2.3.0] - 2027-01-02

### 新增

- **系列（Series）免費自動翻譯與補齊機制**（純 Python 標準庫，無需第三方套件或 API Key，可透過 `EVA_AUTO_TRANSLATE_SERIES=true` 控制）：
  - 新增 `eva/services/translator.py` 免費雙端點翻譯引擎：主力採用 Google Chrome 字典端點（`clients5.google.com/translate_a/t?client=dict-chrome-ex&sl=auto&tl=zh-TW`，批次打包且筆數不符自動退回逐筆查詢防錯位），備援採用 MyMemory（`api.mymemory.translated.net`）；寫入 `series_translations` 一律採 `INSERT OR IGNORE`，絕不覆蓋既有人工精修譯文，網路例外或限流僅記警告不中斷主流程。
  - 擴充 `series_translations` 資料表新增 `provider TEXT NOT NULL DEFAULT 'manual'` 欄位（既有資料自動 `ALTER TABLE` 遷移並標記為 `manual`）。
  - 串接全部 4 個 `videos.series` 寫入入口自動補翻：`eva_cli.py enrich`、`eva_cli.py fetch`、Web「線上查詢」背景匯入，以及詳情頁編輯存檔（`PATCH /api/videos/<id>` 背景非阻塞執行緒，延遲匯入維持 `Stage 2 (viewer)` 零依賴隔離）。
  - 新增 CLI 補洞指令 `python3 eva_cli.py translate-series [--dry-run | --apply] [--limit N]`（全繁體中文 `--help`，支援 `--logfile`）。
  - 新增 `POST /api/ops/series/translate`（唯讀模式強制 `403 Forbidden`）及「系統總覽」`untranslated_series` 計數；「系統維運 → 系統總覽」頂部操作列（「線上備份」左側）新增 **「補齊未翻譯系列」** 按鈕（有待翻項目時顯示 `(N)` 徽章，僅非唯讀模式顯示）。

## [2.2.0] - 2027-01-02

### 新增

- **系列（Series）雙語顯示 `原文（中文）` 與中文反查搜尋**：
  - 新增 `series_translations` 輕量對照表（`eva/core/db.py`、`ensure_series_translations_table`）與匯入腳本（`scripts/import_series_translations.py` ＋ `scripts/data/series_translations.json`，收錄 **380** 筆繁體中文翻譯），`videos.series` 維持純日文原名不受影響；未來新系列無翻譯時自動僅顯示原文，補表後免重 build 即刻生效。
  - 後端 `GET /api/ops/hot-facets` 支援同時以**日文原名或繁體中文關鍵字**篩選熱門系列並回傳 `label_zh`；`GET /api/search`、`GET /api/videos/<id>` 與 `POST /api/pilot/metadata-lookup` 同步回傳 `series_zh`。
  - 前端新增 `formatSeriesBilingual()`，於「熱門查詢」膠囊、「首頁篩選標籤」、「作品詳情頁（系列 / 來源）」與「資料補齊單選視窗」統一顯示 **`原文（中文）`**（編輯表單保留純原名輸入）。

## [2.1.0] - 2027-01-02

### 新增

- **儲存池掛載狀態常駐快照與「掛載狀態檢測」按鈕**：後端改於啟動／首次查詢時對現役儲存池（`is_active = 1`，含非唯讀 `ARIA2_INBOX`）偵測一次並保存快照，`GET /api/stats/overview` 與 `GET /api/videos/<id>` 一律只讀快照、不再於開網頁或切頁時觸發即時磁碟／SMB 探測；「系統維運 → 系統總覽」新增 **「掛載狀態檢測」** 按鈕（`POST /api/ops/mounts/refresh`）與上次檢測時間顯示（唯讀模式強制 `403`）。
- **現役儲存池模擬「在線／離線」開關**（僅非唯讀模式顯示）：「系統總覽」每個現役池卡片新增繁體中文 `在線`／`離線` 模擬切換（`POST /api/ops/mounts/simulate`，僅記憶體覆寫、不動實體掛載，顯示「模擬」標籤），按下「掛載狀態檢測」時自動清除模擬並恢復真實狀態。
- **目標儲存庫離線時播放按鈕反灰且停用**：作品詳情頁 `media_files` 附加快照計算之 `root_mounted`；離線時儲存庫徽章轉灰並標示「（離線）」，`▶ 播放` 按鈕反灰、`disabled` 且無法點擊。
- **舊儲存池軟退役工具（`scripts/retire_legacy_roots.py`）**：支援 `--dry-run` / `--apply` 與 `--logfile`，將永久刪除的舊池（`CSD_CACHEDEV3`、`CSD_VOL02`、`LEGACY_ORIGIN_TXT`、`PSE_CACHEDEV3`）標記為 `is_active = 0, is_legacy = 1`，殘留 `present`/`active` 紀錄依 Append-Only 原則標記為 `deleted` 並追加 `location_transitions`（`action='delete'`）稽核紀錄。

### 變更

- **已退役歷史池預設收合**：「系統總覽 → 儲存池與冷熱分離掛載狀態」將 `is_active = 0` 舊池移出在線／離線計數，收合於獨立 **「已退役歷史池（N）」** 折疊列（卡片標示「已退役」且不提供模擬開關）。
- **離線 CIFS/SMB 快速預檢**：`is_storage_root_mounted()` 對 `cifs` / `smb3` 掛載點先以 `0.4s` TCP `445` 預檢，避免冷儲存 NAS 關機時卡死於核心逾時。

## [2.0.0] - 2027-01-02

### 新增

- 新增 **線上播放（串流）** 功能（僅非唯讀模式啟用；唯讀模式隱藏所有播放與引擎切換介面，且後端串流端點一律回傳 `403 Forbidden`；`Stage 2 (viewer)` 與 `eva-viewer` 精簡查詢包維持零 FFmpeg／零串流依賴）：
  - **四級智慧分流引擎**（`eva/services/streamer.py`）：
    1. **原畫直出（Direct Play）**：標準 HTTP `206 Partial Content` 分塊串流（512 KB 塊、支援 `Range` 拖曳與靜默處理 `BrokenPipeError`），零 CPU／GPU 負擔。
    2. **無損封裝（Remux HLS）**：`.mkv` / `.ts` 等內含 H.264／HEVC 影片採 `-c:v copy` 即時封裝 HLS，4K 大檔亦低負載流暢播放。
    3. **GPU 優先即時轉碼（Intel VAAPI HLS）**：`.avi` / `.wmv` / `.rmvb` 等老舊格式優先透過 `h264_vaapi` 硬編（CPU 軟解相容所有老格式），初始化失敗時自動降級 `libx264` 軟編備援；內建並發上限（預設 `2` 路）、15 秒心跳續命、關窗即時釋放與 35 秒閒置自動回收。
    4. **不支援優雅降級與除錯紀錄**：`.iso`、檔案缺失、儲存池離線或解碼失敗時於 UI 顯示友善原因，並以全域純文字格式寫入 `logs/eva_stream_YYYYMMDD.log`。
  - **編碼快取表（`media_streams`）**：自動建立並快取每支已播放影片的編碼、解析度、時長、策略與失敗原因（依 `size_bytes + mtime_ns` 自動失效），詳情頁同步顯示編碼摘要標籤（如 `1080p · H264 · AAC · 176m`）。
  - **雙引擎播放器彈窗（`VideoPlayerModal.tsx`）與系統維運開關**：同時整合 **`西瓜 (xgplayer + xgplayer-hls)`**（預設）與 **`原生 (<video> + hls.js)`** 並以動態 `import()` 懶載入（首頁主包零增加），掛載於 `App.tsx` 最外層確保 Pixel Fold 摺疊／展開不斷流；可於「系統維運 → 系統總覽」切換預設引擎（記錄於本裝置 `localStorage`）。
  - **容器 GPU 支援**：`Dockerfile` 的 `Stage 3 (runtime)` 安裝同源 `ffmpeg` 與 Intel VAAPI 驅動，`docker-compose.yml` 掛載 `/dev/dri:/dev/dri` 並透傳串流選填參數。

## [1.7.2] - 2027-01-02

### 修復

- 修復平板／Pixel Fold 展開雙欄首頁因自動預選第一筆作品，點擊「系統維運」（或切換為網格／清單版型、摺疊螢幕）時未清除 `selectedId` 而意外彈出整頁作品詳情抽屜蓋住頁面的問題（同步加入切換當下零閃爍防護，且不影響主動點擊作品或 `#video=<id>` 深層連結）。

## [1.7.1] - 2027-01-02

### 變更

- 新增與頁面左上角漸層膠捲品牌圖標一致的瀏覽器分頁 Favicon（`web-react/public/favicon.svg`）。

## [1.7.0] - 2027-01-02

### 新增

- 「系統總覽 → 儲存池與冷熱分離掛載狀態」新增 **`Aria2下載池`** 監控項目（`ARIA2_INBOX`，路徑由 `EVA_INBOX_DIR` / `EVA_HOST_INBOX_DIR` 驅動，僅非唯讀模式顯示、不更動 `mv.db` Schema），即時檢測掛載狀態並統計待入庫檔案與影片檔數量（首頁「指定儲存池」篩選下拉自動排除虛擬監控池）；`docker-compose.yml` 同步為 `/app/inbox` 啟用 `rslave` 掛載傳播並透傳 `EVA_HOST_INBOX_DIR`。

### 變更

- 「系統總覽 → 儲存池與冷熱分離掛載狀態」改依儲存池名稱（`root_code`）順序排列，並將未掛載／離線的儲存池預設收合為可展開折疊區塊（標題列同步顯示在線與離線數量）。

## [1.6.0] - 2027-01-02

### 新增

- 「資料補齊（JAV-Pilot 單選確認）」按下「帶入表單」時，若作品原本缺少本機封面且所選候選項目含有封面網址，會立即呼叫 `POST /api/videos/<id>/cover-from-url` 同步下載封面至 `EVA_COVERS`、登記 `mv.db`（`asset_type='cover'`、`is_primary=1`）並預建 WebP 縮圖（無論最後是否點擊「儲存變更」皆已生效）；既有本機封面不會被覆蓋，補齊亦不會修改主表 Metadata、不受 `is_metadata_locked` 阻擋，且就地刷新封面時會保留編輯模式與尚未儲存的表單草稿。
- 「系統維運」新增 **「熱門查詢」** 分頁（`?tab=hot`，僅非唯讀模式顯示；後端 `GET /api/ops/hot-facets` 於唯讀模式強制回傳 `403`）：整合「熱門演員」、「熱門片商（Maker）」、「熱門系列（Series）」、「熱門番號前綴（Prefix）」四大膠囊排行，支援 `Top 30 / 60 / 100` 切換（預設 `60`）與頂部即時名稱篩選，點擊即跳轉首頁「全部作品」、清除既有搜尋關鍵字並精準篩選（同步擴充 `/api/search` 支援 `maker` 與 `series` 精準條件，並強化一般番號前綴邊界匹配，避免如 `SW` 誤中 `SWAG-001`）。

### 變更

- 「系統維運」頁分頁精簡並調整為「系統總覽」、「熱門查詢」、「搬移任務」、「線上查詢」（唯讀模式僅保留「典藏統計」並自動隱藏頂部單一分頁列）；「系統總覽」核心計數矩陣第 10 格由「待識別 / 無番號」改為「磁力連結總數」（維持 5×2 整齊格線），原系統總覽下方「熱門典藏演員」區塊移入「熱門查詢」分頁。
- 「線上熱備份 mv.db」按鈕更名為「線上備份」，並於按鈕左側顯示上次備份時間（自動讀取 `EVA_BACKUP_DIR` 最新 `.db` 備份檔，唯讀模式隱藏且不暴露主機絕對路徑；滑鼠懸停可檢視備份檔名與大小）；每次進入或切換回「系統總覽」分頁時自動重新檢測儲存池掛載狀態、核心統計與上次備份時間。
- 首頁副標、搜尋框提示文字與系統維運按鈕提示文案同步移除「路徑反查」、「待識別轉正」與「NAS 掃描」描述。

### 移除

- 移除 Web 端的「舊路徑反查」、「待識別轉正」與「NAS 掃描」功能與相關前後端程式碼（刪除 `LocationLookupPage.tsx`、`TriagePage.tsx`、`PromoteModal.tsx`、`ScanModal.tsx`、`useScanner.ts` 以及 `/api/locations/lookup`、`/api/triage*`、`/api/scanner/*` 端點與 `/lookup`、`/triage` 路由）。後端 CLI（`eva_cli.py scan` 與 `eva/services/scanner.py`）完整保留。

## [1.5.0] - 2027-01-02

### 新增

- 作品詳情頁編輯表單新增 **「資料補齊」** 按鈕與單選確認視窗（僅非唯讀模式編輯時顯示）：向 JAV-Pilot 即時查詢並依 **方案 A**（綜合最佳 ＋ 各單一來源如 JavBus／JavDB／FC2／FC2DB）提供 Radio 單選（限帶回 1 筆），確認後先填入編輯表單草稿（不直接寫入 DB），並保留表單原值、僅覆寫候選非空欄位（不更動備註與鎖定狀態）。
- 「系統維運 → 線上查詢」模式切換列新增 **`Top New 10`**（JAVDB 有碼日榜 ＋ FANZA AV 日榜，各取前 10 筆去重）與 **`Top Hot 10`**（JAVDB 有碼週榜 ＋ FANZA AV 實時榜，各取前 10 筆去重），點擊即快速拉取榜單並比對 `mv.db` 在庫狀態，預設僅勾選未收錄作品；封面代理一併支援 `dmm.co.jp` Referer。

### 變更

- 檢索列排序選單精簡為 5 個純欄位（發行日期、評分、檔案容量、更新時間、番號）並於旁側新增 **升冪／降冪切換圖示按鈕**；後端 `/api/search` 擴充至完整 10 組雙向排序（新增 `rating_asc`、`size_asc`、`updated_asc`、`code_desc`），且升／降冪皆保持無日期／無評分／0 B 容量／無番號作品置底。

## [1.4.0] - 2027-01-02

### 新增

- 頂部導覽列左上角圓形膠捲圖標新增「首頁縮圖顯示切換」開關（純記憶體狀態，不寫入 `localStorage`）：預設隱藏首頁所有卡片縮圖（不發送縮圖請求）並改以緊湊純文字卡片排版呈現；點擊開啟後圖標外圍會亮起柔和光暈（亮／暗雙模式適配）並恢復顯示縮圖。Pixel Fold 11 / 平板展開雙欄之右側內嵌詳情封面同步連動隱藏，單獨點開詳情抽屜與其他頁面不受影響。

## [1.3.0] - 2027-01-02

### 新增

- 「系統維運」頁面於「搬移任務」後新增 **「線上查詢」** 分頁（`?tab=online`，遵循唯讀規範僅於非唯讀模式顯示，後端 `/api/pilot/*` 於唯讀模式強制回傳 `403`）：
  - 支援 **番號查詢**（單筆／多筆，即時取得完整 Metadata 與磁力，`FC2` 自動切源）與 **演員查詢**（快速列表預覽，僅對勾選寫入 DB 的作品補抓磁力）。
  - 查詢結果自動比對 `mv.db` 標註「未收錄／DB 已有／NAS 已在庫」並預設僅勾選未收錄作品；提供一鍵「僅選未收錄／全選／取消全選」。
  - 勾選寫入 DB 統一採輕量背景進度輪詢（支援即時進度條與新增／更新／封面／失敗統計），預設勾選同步下載封面至 `EVA_COVERS` 並建立 WebP 縮圖，嚴格保護 `is_metadata_locked = 1` 與留存 `ingestion_runs` 稽核紀錄。
  - 新增防盜鏈封面預覽代理 `/api/pilot/cover-proxy`（含 SSRF 內網阻擋防護），並於 `docker-compose.yml` 支援唯讀掛載 JAV-Pilot `.env` 目錄（單一真相來源）。

## [1.2.0] - 2027-01-02

### 新增

- 作品詳情頁新增「入庫」按鈕與確認視窗（僅非唯讀模式且具標準番號作品顯示）：自動遞迴掃描 `EVA_INBOX_DIR`（`/vol1/1000/Aria2`）下符合番號的**目錄與散檔**，偵測 `.aria2`/`.part`/`.!qb` 未完成檔防呆，依規則搬移至 `JCD_AVS`（三層目錄）或 `JCD_FC2`（扁平目錄）並採完整 **SHA-256 重讀校驗**；封面自動分離歸檔至 `EVA_COVERS` 並建立 WebP 縮圖，略過 `.torrent`/`.url`/`.html`/`.txt` 等雜檔，預設勾選入庫完成後清理來源空目錄／殘留雜檔，同時完整維護 `mv.db`（Append-Only Provenance 與鎖定 Metadata 保護）。
- 「系統維運」頁面於「待識別轉正」後新增 **「搬移任務」** 分頁（`?tab=jobs`，唯讀模式隱藏）：新增 `transfer_jobs` 永久留存資料表與單工 FIFO 背景搬移佇列（重啟自動將殘留任務標記為 `interrupted`），支援即時查看進行中／排隊中進度條、速率與活動任務徽章，並提供歷史搬移紀錄關鍵字搜尋、狀態／目標池篩選與逐檔明細展開。

### 修復

- 修正 Docker 容器以通用路徑（`/app/covers`、`/app/avs/...`）掛載時，「系統維運 → 儲存池掛載狀態」誤將 `EVA_COVERS`、`JCD_AVS`、`JCD_FC2` 判為「未掛載 / 離線」的問題；改為依 `JCD_AVS` 動態推導容器父層掛載對應前綴並排除「資料庫預期有檔但實際為空」的佔位目錄誤判，同時讓容器內執行額外儲存池掃描可自動對應掛載路徑。

## [1.1.0] - 2027-01-02

### 新增

- 影片檢索篩選列新增「審查」篩選膠囊（位於「全部作品」與「NAS 在庫」之間），自動篩選最近 30 日（含）內入庫、具備磁力連結、具備封面且尚未於 NAS 在庫的作品，方便快速檢視待下載清單。
- 「系統維運」頁面新增分頁切換列（`?tab=overview|lookup|triage`），將「NAS 掃描」、「舊路徑反查」與「待識別轉正」（唯讀模式自動隱藏）整合至統一維運介面。

### 變更

- 影片檢索頁面的預設篩選條件與「重設」按鈕恢復狀態，由「全部作品」調整為「審查」；若自系統維運點擊熱門演員跳轉檢索，則自動切換為「全部作品」以顯示該演員所有作品。
- 頂部導覽列最右側原本的「NAS 掃描」按鈕調整為「系統維運」入口（唯讀模式顯示「典藏統計」）；行動端底部導覽列同步精簡為「檢索」與「系統維運」兩項。
- 原 `/lookup` 與 `/triage` 路由及主搜尋欄的舊路徑智慧跳轉，統一導向 `/ops?tab=lookup` 與 `/ops?tab=triage` 並保留查詢參數。

### 移除

- 移除頂部導覽列中央的四顆功能分頁按鈕（影片檢索、舊路徑反查、待識別轉正、系統維運），改由左上角品牌標誌返回檢索首頁、右上角按鈕進入系統維運，讓整體版面更加精簡聚焦。
