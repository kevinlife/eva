# Project Eva · 小姐姐狂想曲

**語言：** [English](README.md) | **繁體中文** | [简体中文](README.zh-CN.md)

個人影音典藏庫存（`mv.db`）、多來源磁力連結、全歷程實體位置追蹤與響應式 Web 查詢系統。

---

## 一、功能總覽

### 1. Web 查詢系統「小姐姐狂想曲」
- **極簡溫潤治癒美學（亮／暗雙模式）**：
  - 晨霧奶白（`#F6F4EF`）／深夜助眠深藍黑（`#0D111A`）、`28px` 有機大圓角、絲滑漸變呼吸光球、微擬物觸感按鈕。
- **三形態響應式自適應佈局**：
  - **電腦桌面（`≥ 1180px`）**：水平置中寬幅舞台（`1280px`/`1320px`）＋網格／清單切換＋右側滑出詳情抽屜（支援 `#video=<id>` 深度連結、`/` 快捷搜尋、`Esc` 關閉）。
  - **平板／Pixel Fold 11 展開內屏（`720px–1179px`）**：自動切換為 **雙欄主從工作台**（左欄檢索清單 ＋ 右欄常駐即時詳情）；切頁（如進入系統維運）、切換版型或摺疊螢幕時自動清除雙欄預選狀態，避免意外彈出詳情抽屜。
  - **行動裝置／Pixel Fold 11 摺疊封面屏（`< 720px`）**：單欄高觸控卡片流、一鍵複製路徑／最佳磁力按鈕、底部懸浮導覽塢。
- **高速檢索與篩選**：
  - 支援番號（含舊碼變體與壓縮鍵）、演員、中日文片名、片商、發行日區間與儲存池篩選（SQLite FTS5 Trigram 二階段查詢）。
  - 快速篩選列：**`全部作品`、`審查`**（預設 — 最近 30 日（含）內入庫、具備磁力連結與封面且尚未於 NAS 在庫）、**`NAS 在庫`、`僅磁力`、`在庫＋磁力`、`無庫存紀錄`**，以及收藏、品質與資產條件（與後端權重邏輯一致，全裝置自動折行顯示）：**`★ 我的最愛`** · **`清晰無碼` ＞ `4K` ＞ `無碼` ＞ `中字` ＞ `僅封面` ＞ `多檔版本` ＞ `缺片名` ＞ `FC2` ＞ `🔒 已鎖定`**（於預設「審查」下啟用「我的最愛」或「已鎖定」會自動切換為「全部作品」）。
  - **單人「我的最愛」**：首頁各卡片標題前與詳情頁頂部工具列皆提供星星／收藏切換（`POST /api/videos/<id>/favorite`，自動遷移 `videos.is_favorite` / `favorited_at`；樂觀更新、防手滑暫留畫面、不動 `updated_at`、不受 `is_metadata_locked` 阻擋）。唯讀模式保留兩組篩選膠囊並僅顯示靜態實心星。
  - 雙向排序切換：排序下拉選單精簡為 5 欄位（**發行日期／評分／檔案容量／更新時間／番號**），旁側提供 **升冪／降冪切換圖示按鈕**（後端支援完整 10 組排序，空值／無評分／0 B／無番號一律置底）。
  - 精簡導覽與系統維運：移除頂部導覽列中央四顆分頁按鈕（左上角品牌標誌返回首頁、右側按鈕進入 **「系統維運」**，唯讀模式顯示「典藏統計」）；「系統維運」透過分頁列（`?tab=overview|hot|jobs|online`）整合 **系統總覽**、**熱門查詢**、**搬移任務** 與 **線上查詢**（管理與維運功能一律於唯讀模式隱藏，唯讀模式僅顯示單頁並隱藏分頁列），行動端底部導覽精簡為 **「檢索」** 與 **「系統維運」** 兩項。**「系統總覽」** 於 5×2 核心計數矩陣下方統一排列三條同規格操作列（僅非唯讀模式顯示）：**線上播放器引擎**、**系列繁體中文對照**（**「補齊未翻譯系列」**）與 **資料庫線上備份**（顯示 `EVA_BACKUP_DIR` 最新 `.db` 備份時間與大小），核心計數矩陣第 10 格顯示 **「磁力連結總數」**，且每次進入或切換回「系統總覽」時自動重檢儲存池掛載狀態與統計。儲存池清單按名稱（`root_code`）順序排列、離線儲存池預設收合（可展開），並於非唯讀模式動態新增 **`Aria2下載池`**（`ARIA2_INBOX`）掛載監控與待入庫檔數統計（`/app/inbox` 啟用 `rslave` 掛載傳播並透傳 `EVA_HOST_INBOX_DIR`）；同時支援 Docker 容器通用路徑自動對應並排除未掛載之空佔位目錄。
  - **熱門查詢（`?tab=hot`，僅非唯讀模式顯示）**：整合 **熱門演員**、**熱門片商（Maker）**、**熱門系列（Series）** 與 **熱門番號前綴（Prefix）** 四大膠囊排行，支援 `Top 30 / 60 / 100` 切換（預設 `60`）與頂部即時關鍵字篩選（後端 `GET /api/ops/hot-facets` 於唯讀模式強制回傳 `403`）。系列支援透過 `series_translations` 對照表（`scripts/import_series_translations.py`，380 筆）在熱門查詢、篩選標籤、詳情頁與資料補齊視窗統一顯示 **`原文（中文）`**，並支援同時以日文原名或中文關鍵字搜尋（無譯名的新系列自動僅顯示原文）。啟用 `EVA_AUTO_TRANSLATE_SERIES=true`（預設）時，由 `enrich`、`fetch`、線上查詢匯入或編輯存檔寫入的新系列會自動透過免金鑰端點（Google 字典批次主力＋MyMemory 備援，`INSERT OR IGNORE` 不覆蓋人工譯文）補齊繁體中文對照，「系統維運 → 系統總覽」並提供 **「補齊未翻譯系列」** 手動按鈕（`POST /api/ops/series/translate`）。點擊任一膠囊即跳轉首頁「全部作品」、清除手打搜尋關鍵字並精準篩選（`/api/search` 同步支援 `maker` 與 `series` 篩選並強化一般番號前綴邊界匹配）。
  - **線上查詢與背景匯入（僅非唯讀模式顯示）**：透過 JAV-Pilot 即時支援 **番號查詢**（單筆／多筆，即時取磁力且 `FC2` 自動切源）、**演員查詢**（快速清單預覽）、**`Top New 10`**（JAVDB 有碼日榜 ＋ FANZA AV 日榜）與 **`Top Hot 10`**（JAVDB 有碼週榜 ＋ FANZA AV 實時榜）。結果自動比對 `mv.db` 標註「未收錄／DB 已有／NAS 已在庫」並預設僅勾選未收錄作品；提供防盜鏈封面預覽代理（含 SSRF 內網阻擋與 `dmm.co.jp` Referer）、輕量背景進度輪詢寫入 DB（預設同步下載封面至 `EVA_COVERS` 並建 WebP 縮圖），嚴格保護 `is_metadata_locked = 1` 並寫入 `ingestion_runs` 稽核紀錄。
  - **詳情頁編輯「資料補齊」（僅非唯讀模式編輯時顯示）**：於編輯表單標題列點擊「資料補齊」，向 JAV-Pilot 即時查詢並以 **方案 A**（綜合最佳 ＋ 各單一來源如 JavBus／JavDB／FC2／FC2DB）提供 Radio 單選確認視窗；確認後僅將候選非空欄位填入編輯草稿（保留表單原值，不動備註與鎖定狀態）。若作品原本缺少本機封面且候選有封面網址，按下「帶入表單」將立即呼叫 `POST /api/videos/<id>/cover-from-url` 下載至 `EVA_COVERS`、登記 `mv.db` 並預建 WebP 縮圖（無論是否按存檔皆生效，不覆蓋既有封面，且就地刷新預覽時保留編輯表單草稿）。
  - **首頁縮圖隱私開關**：頂部導覽列左上角圓形膠捲圖標可切換首頁縮圖顯示（純記憶體狀態，不寫入 `localStorage`）。預設隱藏首頁卡片縮圖（不發縮圖請求）並改為緊湊純文字排版，Pixel Fold / 平板展開雙欄右側內嵌詳情封面同步隱藏；點擊開啟後圖標外圍亮起柔和光暈並恢復顯示圖片。單獨點開詳情抽屜與其他頁面不受影響。瀏覽器分頁 Favicon（`/favicon.svg`）與左上角漸層膠捲品牌圖標一致。
  - **一鍵入庫（僅非唯讀＋標準番號作品顯示）**：詳情頁提供 **「入庫」** 按鈕與確認視窗，遞迴掃描 `EVA_INBOX_DIR`（含子目錄與散檔），偵測並阻擋未完成 `.aria2`/`.part`/`.!qb`/`.tmp` 下載檔；影片／字幕／`.nfo` 採完整 **SHA-256 重讀校驗**搬移至 `JCD_AVS`（三層目錄）或 `JCD_FC2`（`FC2` 開頭扁平目錄），封面分離歸檔至 `EVA_COVERS` 並建立 WebP 縮圖，略過 `.torrent`/`.url`/`.html`/`.txt` 等雜檔且預設勾選清理來源目錄／空父層；搬移採單工 FIFO 背景佇列並永久留存於 `mv.db`（`transfer_jobs`），可於 **「搬移任務」** 分頁即時監控進度與查詢歷史逐檔明細。
  - **一鍵磁力下載（僅非唯讀＋無 NAS 在庫作品顯示）**：磁力卡片提供 **「Aria2 下載」** 與 **「115lite 下載」** 按鈕，點擊先彈出二次確認視窗（`POST /api/downloads/submit` 具唯讀與在庫雙重防呆）。
  - **線上播放（串流，僅非唯讀模式顯示）**：直接於瀏覽器播放 NAS 在庫影片，採四級智慧分流（**原畫直出** HTTP `206 Partial Content` 512 KB 分塊 `Range` 拖曳 → **無損封裝 Remux HLS** `-c:v copy` → **Intel VAAPI `h264_vaapi` 硬編即時轉碼**並支援 `libx264` CPU 自動降級 → **不支援優雅降級**並以純文字格式記錄於 `logs/eva_stream_YYYYMMDD.log`）。自動以 `media_streams` 資料表快取影片編碼與分流策略（依 `size_bytes + mtime_ns` 自動失效），詳情頁顯示編碼摘要標籤。整合雙懶載入播放器引擎：**`西瓜 (xgplayer + xgplayer-hls)`**（預設）與 **`原生 (<video> + hls.js)`**，可於「系統維運 → 系統總覽」即時切換（存於 `localStorage`）；播放器掛載於頂層確保 Pixel Fold 摺疊／展開不斷流。右下角提供緊湊分段膠囊 **`原畫 | 720p | 480p`**（每次開新片預設 **`原畫`**、自動防升頻，切換時採 FFmpeg 輸入端 `-ss` 從當前秒數續播，搭配 Intel GPU `scale_vaapi`／`h264_vaapi -rc_mode VBR` 碼率封頂與 CPU `libx264` VBV 降級，且不覆寫原畫快取策略）。標頭內建常駐即時遙測膠囊（**`Bitrate · FPS · 緩衝 Xs`**，有掉幀時自動警示，行動端於底欄提供精簡按鈕），點擊可展開毛玻璃 **「詳細串流統計（Stats for Nerds）」浮卡**，對照顯示即時／來源碼率與幀率、掉幀率、緩衝與 HLS 頻寬（`MB/s`）、原始／播放解析度、視訊與音訊編碼細節、容器大小及串流／引擎／快取狀態；並內建轉碼並發上限（預設 `2` 路）、15 秒心跳續命、關窗即時釋放與 35 秒閒置自動回收。目標儲存庫離線時，該筆 **`▶ 播放`** 按鈕自動反灰並停用。
  - **掛載快照、「掛載狀態檢測」與模擬開關**：現役儲存池（`is_active = 1`，含 `ARIA2_INBOX`）改為首次讀取偵測一次並保存於記憶體快照（含 `0.4s` CIFS/SMB TCP `445` 預檢避免離線卡死），開網頁或詳情頁零即時 I/O。「系統維運 → 系統總覽」提供 **「掛載狀態檢測」** 按鈕（`POST /api/ops/mounts/refresh`，清除模擬並重檢）、現役池繁體中文 **`在線`／`離線`** 模擬開關（`POST /api/ops/mounts/simulate`，僅記憶體狀態、不動實體掛載），並將 `is_active = 0` 舊池收合於獨立 **「已退役歷史池」** 折疊列（不計入在線／離線數）。
- **領域約定與資料不變量**：
  - `_C` 代表中文字幕（`is_ch_sub = 1`）。
  - `_LTX` 代表清晰無碼流出（`is_ltx = 1` 且 `is_uncensored = 1`），**磁力最佳排序權重高於一般無碼**。
  - 實體位置採 **Append-Only Provenance**（只增不刪，完整留存搬移歷史與遷移時間軸）。
  - 支援人工編輯 Metadata 並鎖定（`is_metadata_locked = 1`），保護不被自動爬蟲覆蓋。
- **冷熱分離封面與鏡像 WebP 縮圖**：
  - 封面原圖統一存放於 `EVA_COVERS`（由 `EVA_COVER_DIR` / `EVA_HOST_COVER_DIR` 指定），即使冷儲存 NAS 離線仍可正常顯示。
  - 縮圖快取存放於 `EVA_THUMB_CACHE_DIR`（`<cover_dir>/.thumbs/`），維持與 `EVA_COVERS` 相同的 **鏡像子目錄結構**（例：`.thumbs/S/SNOS/SNOS-535/1490442L_C_w560.webp`）。
  - 縮圖 API 支援檔案指紋版本參數 `?v=`（帶 `?v=` 回傳 `public, max-age=604800, immutable`；無 `?v=` 回傳 `public, max-age=0, must-revalidate`），原圖升級後瀏覽器立即失效更新；並統一行動／折疊／桌面卡片與詳情封面為 `3:2` 比例（`object-top` 對齊防切頭）。
- **唯讀查詢模式（`EVA_READONLY=true` / `--readonly`）**：
  - 後端所有 `POST` / `PATCH` / `DELETE` 與 `/api/ops/hot-facets`、`/api/ops/series/translate`、`/api/jobs*`、`/api/pilot/*`、`/api/videos/*/cover-from-url`、`/api/videos/*/favorite`、`/api/media/*/play-session`、`/api/media/*/stream`、`/api/stream/*` 一律回傳 `403 Forbidden`。
  - 前端自動隱藏「熱門查詢」、「搬移任務」、「線上查詢」、「播放」按鈕、「播放器引擎」開關、「補齊未翻譯系列」按鈕、「編輯／鎖定／設為主封面」與「線上備份」按鈕，並將「系統維運」切換為「典藏統計」（隱藏單一分頁列）。
  - 精簡版 `Stage 2 (viewer)` Docker 映像與 `eva-viewer` 查詢包維持零 `ffmpeg` 與零 `eva/services/streamer.py` 依賴。

### 2. CLI 工具（`eva_cli.py`）
全繁體中文 `--help`，純文字輸出至 `stdout`；傳入 `--logfile`（支援 `{program}`、`{timestamp}`）時逐行鏡像寫檔，`--help` 絕不建立目錄或寫檔。

| 指令 | 說明 |
| :--- | :--- |
| `python3 eva_cli.py stats` | 顯示 `mv.db` 健康度與筆數摘要 |
| `python3 eva_cli.py scan --dry-run \| --apply [--root CODE\|all] [--reconcile-csd-prefix PFX] [--backfill-hash]` | 增量掃描主庫或獨立集群（如 `JCD_FC2`），支援跨池搬移認領與消失／missing 留痕 |
| `python3 eva_cli.py dedup --dry-run \| --apply [--levels L1,L2]` | 分層影片去重（L1/L2 可移除，L3 僅報告，L4 分段嚴格保護） |
| `python3 eva_cli.py enrich [--metadata] [--cover] [--upgrade-small-covers] [--min-cover-width 400] [--code X] [--limit N] [--dry-run]` | 透過多來源 Fallback 鏈補齊缺漏 Metadata（`FC2` 自動聯合查詢 `javdb + fc2 + fc2db` 並支援 WebP 封面）、自動升級 `jdbstatic.com/thumbs/` → `/covers/` 大圖、下載封面，並可選重抓升級低解析度小封面 |
| `python3 eva_cli.py fetch [tophot:10 \| topnew:10 \| id:CODE \| actors:NAME]` | 自 JAV-Pilot 抓取磁力與 Metadata 寫入 `mv.db` |
| `python3 eva_cli.py magnet id:CODE \| actors:NAME` | 查詢最佳磁力與 NAS 在庫狀態 |
| `python3 eva_cli.py download id:CODE \| actors:NAME[:N] [--dltool 115lite\|aria2]` | 將 BestChoice 磁力送出至下載器 |
| `python3 eva_cli.py status [--dltool 115lite\|aria2]` | 查詢下載進度 |
| `python3 eva_cli.py recompute` | 全表重算磁力旗標與最佳磁力（`_LTX` 優先） |
| `python3 eva_cli.py migrate-covers --dry-run \| --apply` | 安全搬移封面原圖至 `EVA_COVER_DIR`（保留結構與歷程） |
| `python3 eva_cli.py thumbs --dry-run \| --apply [--widths 320,560,960] [--code X] [--limit N] [--force]` | 預先批次產生鏡像 WebP 縮圖快取 |
| `python3 eva_cli.py translate-series --dry-run \| --apply [--limit N]` | 掃描並透過免費端點補齊 `series_translations` 未翻譯系列（`INSERT OR IGNORE`） |
| `python3 eva_cli.py backup [--output PATH]` | 執行 SQLite WAL 線上熱備份 |
| `python3 eva_cli.py export-viewer [--output DIR] [--with-db] [--compact-db]` | 匯出獨立唯讀精簡查詢包（不含爬蟲、掃描、去重與任何憑證） |

---

## 二、快速開始與組態說明

### 1. 環境變數（純 `.env`）
- **開發環境（DEV）**：集中管理目錄下的 `Eva.dev.env`（權限 `0600`）
- **正式環境（Production）**：固定放置於部署根目錄下的 `.env`（未追蹤檔案，`git pull` 不會覆蓋）
- **範本檔案**：[.env.example](.env.example)

```bash
cp .env.example .env
chmod 600 .env
# 依實際環境填入 EVA_HOST_COVER_DIR、EVA_HOST_AVS_ROOT、EVA_HOST_LOG_DIR 等主機路徑
# 選填獨立集群（如 JCD_FC2、JCD_VR）：設定 EVA_EXTRA_ROOTS 與 EVA_ROOT_<CODE>_*
```

### 2. Docker Compose 正式部署（完整管理版）
```bash
cd /path/to/prod/Eva
docker compose up -d --build
```
- `docker-compose.yml` 內部統一使用通用容器路徑（`/app/data`、`/app/backups`、`/app/covers`、`/app/avs`、`/app/inbox`、`/app/javpilot`、`/app/logs`），主機端真實路徑（含入庫來源 `EVA_HOST_INBOX_DIR` 與唯讀掛載的 `EVA_HOST_JAVPILOT_DIR`）與選填服務變數（`ARIA2_*`、`LITE115_*`、`JAV_PILOT_*`）一律由 `.env` 注入透傳。
- 若冷儲存為可能離線的 CIFS/SMB 掛載點，可於 `.env` 設定父層本機目錄 `EVA_HOST_AVS_MOUNT` 與對應的 `EVA_CONTAINER_AVS_ROOT`；透過 `rslave` 掛載傳播（開放寫入以支援入庫搬移）可確保冷儲存關機時容器仍能正常啟動，上線重新掛載後自動恢復可見。
- 日後更新正式環境：`git pull && docker compose up -d --build`
- 預設對外埠號：**`8788`**（可用 `EVA_PORT` 覆寫）
- 健康檢查：`http://<HOST-IP>:8788/api/health`
- 容器 `runtime` 階段已內建 `Pillow`、`ffmpeg` 與 Intel VAAPI 驅動（`intel-media-va-driver-non-free` / `libva-drm2`），支援即時／批次 WebP 縮圖與硬體加速轉碼。
- `docker-compose.yml` 掛載 `/dev/dri:/dev/dri` 提供 Intel VAAPI GPU 透傳，並透傳選填串流參數（`EVA_STREAM_LOG_DIR`、`EVA_HLS_TMP_DIR`、`EVA_MAX_TRANSCODE_SESSIONS`、`EVA_FFMPEG_HWACCEL`、`LIBVA_DRIVER_NAME`）。

```bash
# 查看狀態與日誌
docker compose ps
docker compose logs -f --tail=50

# 預熱全庫鏡像縮圖（建議先 --dry-run 預覽，日誌寫入 /app/logs 對應之主機目錄）
docker exec eva-miss-rhapsody python3 eva_cli.py thumbs --dry-run \
  --logfile '/app/logs/{program}_thumbs_{timestamp}.log'
docker exec eva-miss-rhapsody python3 eva_cli.py thumbs --apply \
  --logfile '/app/logs/{program}_thumbs_{timestamp}.log'
```

### 3. 原生啟動（零外部依賴）
```bash
./start_web.sh                                        # 完整管理模式
python3 -m eva.web.server --readonly --port 8788      # 唯讀查詢模式
```

---

## 三、部署至另一台純查詢主機（Read-Only Viewer）

本專案支援「同倉共源 ＋ 獨立唯讀精簡產物」，查詢機**完全不需要**攜帶爬蟲、掃描器、去重、下載器或任何敏感憑證。

### 方式 A：查詢機沒有 Docker（最輕量，約 130 KB 程式碼 + `dist/`）
```bash
# 1. 在主機產出無 WAL 的精簡查詢包（--compact-db 會清理 raw_json 並 VACUUM）
docker exec eva-miss-rhapsody python3 eva_cli.py export-viewer \
  --output /app/data/dist-viewer \
  --with-db --compact-db

# 2. 將 dist-viewer/ 與預熱好的 .thumbs/ 同步至查詢機（mv.db 建議先傳 .tmp 再原子覆蓋）
# 3. 在查詢機啟動（純 Python 3.11 標準庫，免裝 Pillow）
cd dist-viewer
python3 viewer_server.py --port 8788
```

### 方式 B：查詢機有 Docker（極簡 `viewer` target，無 Pillow）
```bash
docker compose -f docker-compose.viewer.yml up -d --build
```
掛載方式：`data/mv.db` 與 `data/thumbs/` 皆以 `:ro` 唯讀掛載。

---

## 四、設計系統與更新日誌
- 更新日誌（繁體中文，Keep a Changelog 1.1.0）：[docs/CHANGELOG.md](docs/CHANGELOG.md)
- 雙風格設計總覽：[DESIGN.md](DESIGN.md)
- 風格一（極簡溫潤治癒美學）：[.stitch/DESIGN-style1-healing.md](.stitch/DESIGN-style1-healing.md)
- 風格二（絲絨映畫典藏誌）：[.stitch/DESIGN-style2-velvet.md](.stitch/DESIGN-style2-velvet.md)

---

## 五、開發與測試
```bash
# 後端與 API 測試（48 項）
python3 -m unittest discover -s tests -v

# 前端元件架構與型別檢查（於 web-react/）
npm install
npm run typecheck
npm run validate
npm run build
```
