# Project Eva 專案開發與資料規則

## 一、影片檔名與磁力特徵規則（領域約定）
1. **`_C` 代表中文字幕**：檔名含 `_C`（不分大小寫，亦涵蓋 `-C`、`-ch`、`\d+ch`、`中字`、`中文字幕`）通常代表中文字幕版本，解析時標記 `is_ch_sub = 1` / `has_ch_sub = 1`。
2. **`_LTX` 代表清晰的無碼（流出）**：檔名含 `_LTX`（不分大小寫，亦涵蓋 `-LTX`、`LTX`、`leaked`、`leak`）代表清晰度較高的無碼流出版本，其**評分與排序權重高於一般無碼（`is_uncensored`）**；同時必然標記 `is_ltx = 1` 與 `is_uncensored = 1`。
   - 最佳磁力與版本品質排序優先序：`is_ltx`（清晰無碼） > 一般 `is_uncensored` / `4K` > `is_ch_sub`（`_C` 中字） > 封裝格式與檔案大小。

## 二、組態與敏感資訊管理（純 `.env`）
- **不使用 `config.yaml` 或其他設定檔**，所有路徑、連線位址、旗標與敏感憑證一律集中於 `.env`。
- **開發環境（DEV）**：`/vol1/1000/Share/_env/Eva.dev.env`（權限 `0600`）。
- **正式環境（Production）**：部署根目錄下固定為 `.env`。
- **單一真相來源**：JAV-Pilot 帳號密碼透過 `JAV_PILOT_ENV_PATH=/vol1/1000/Share/Docker/JAVPilot/.env` 動態讀取；`aria2` 與 `115lite` 憑證透過 `DL_ENV_PATH` / `MCP_CONFIG_PATH` 動態讀取，避免密碼重複維護。
- 絕不在 console、log 檔或文件輸出任何密碼、Token、API key 或 Authorization header。

## 三、資料庫 (`mv.db`) 不變量
- 主資料庫路徑由 `EVA_DB_PATH` 控制（預設 `/vol1/1000/Share/AGY/Eva/data/mv.db`），完整 Schema 遵循 `PROJECT_EVA_SPEC.md`。
- **實體位置只增不刪（Append-Only Provenance）**：搬移、去重刪除或檔案消失時，絕不硬刪除 `physical_locations`；僅更新 `media_files.status` 與 `physical_locations.location_state` / `departed_at`，並在 `location_transitions` 追加事件。
- **人工優先權保護**：`videos.is_metadata_locked = 1` 時，自動爬蟲與補完流程不得覆蓋主表 Metadata 欄位（僅允許更新 `video_sources` 與 `magnets`）。
- **最佳磁力唯一性**：`magnets` 具有 `uq_magnets_one_best_per_video` 部分唯一索引，寫入一律先設 `is_best_choice = 0`，完成後統一重算。

## 四、掃描與去重預設策略
- NAS 掃描範圍由 `EVA_AVS_ROOT`（`/vol02/1000-0-85ffee02/AVS`）與 `EVA_SCAN_ALPHA_ONLY=true` 控制，僅處理第一層名稱首字為英文字母 `A-Z`（不分大小寫）的目錄。
- **內建未掛載安全保護（Safety Guard）**：根目錄不存在或整池 0 檔而 DB 預期 `>= 10` 個 `present` 檔時，立即中止遺失標記。
- **影片去重層級**：
  - **L1（100% 同檔重複）**：經 `size_bytes → quick_hash → SHA-256` 三層完全確認相同後，預設於 `--apply` **直接刪除**重複檔並記錄至 `mv.db`。
  - **L2（同番號 `_001`/`_002` 重複資料夾）**：整併保留檔回主資料夾（防撞不覆蓋）後，預設於 `--apply` **直接移除**空 `_NNN` 資料夾並記錄至 `mv.db`。
  - **L3（同片多版本，如原版 + `_C` 中字、`.iso` + `.avi`）**：預設**僅輸出報告，不自動刪除**。
  - **L4（真分段影片，如 `cd1`/`cd2`、`A`/`B`/`C`）**：**嚴格保護跳過，禁止誤刪**。

## 五、封面與縮圖存放原則（冷熱分離）
- 原圖存檔案目錄、`mv.db` 僅存路徑索引（不將圖片存為 SQLite BLOB）。
- **`JCD_AVS`（`/vol02/1000-0-85ffee02/AVS`，SPA NAS）僅保留影片檔**：由於 SPA 不會長時間開啟，禁止再將封面寫入該目錄。
- **`EVA_COVERS`（`/vol1/1000/Share/AVS`，本機長開 NAS）統一存放所有封面原圖**：無論在庫或無庫存影片，皆維持與 SPA 相同的目錄結構（如 `A/ABP/ABP-003/1132875L.jpg`、`S/SNOS/SNOS-535/SNOS-535-cover.jpg`、`0/...`、`!/...`），確保 SPA 關機時 Web 仍可正常顯示封面。
- **Web 縮圖快取**：存於 `/vol1/1000/Share/AVS/.thumbs/`（對應相同子目錄結構，可隨時重建）。

## 六、日誌與 CLI 慣例
- 回覆、註解、CLI `--help` 與 console 輸出一律使用**繁體中文**。
- 純文字輸出至 `stdout`（不輸出 JSON 至 console 或 log 檔）；傳入 `--logfile`（支援 `{program}`、`{timestamp}`）時逐行鏡像寫檔，未指定時不寫檔。
- `--help` 無論有無傳入 `--logfile` 都絕不建立目錄或寫檔。
- 單行格式：`YYYY-MM-DD HH:MM:SS [LEVEL] 訊息`（`[DEBUG]`、`[INFO]`、`[OK]`、`[SKIP]`、`[WARNING]`、`[ERROR]`）；彙整資訊採 `[SUMMARY]` 版型 B（明細縮排 2 格）。

## 七、多來源爬蟲模組化架構
- 外部來源統一置於 `eva/sources/`，共用 HTTP / Proxy / 限速 / 重試 / 封面下載驗證抽離於 `eva/sources/common.py` 與 `base.py`。
- 每個來源各自獨立 `.py`（`jav_pilot.py`、`javbus.py`、`javdb.py`、`dmm_fanza.py`、`local_nfo.py`），透過 `EVA_ENRICH_SOURCES` 控制 Fallback 順序。

## 八、上線前變更紀錄（`docs/CHANGELOG.md`）
- 每次正式上線（執行 `go production`）前，必須先維護 `docs/CHANGELOG.md`，再進行 `README*.md` 更新、commit、push 與正式環境部署。
- **語言規定**：`docs/CHANGELOG.md` **僅使用繁體中文**（不需建立英文或簡體中文版本）。
- **格式規定**：嚴格遵循 [Keep a Changelog 1.1.0（繁體中文）](https://keepachangelog.com/zh-TW/1.1.0/) 規範：
  - 檔頭固定為 `# 更新日誌` 並附上 Keep a Changelog 與語意化版本說明。
  - 頂部保留 `## [未發布]` 區塊記錄開發中變更；正式上線時將該次變更歸入對應版本與日期（`## [X.Y.Z] - YYYY-MM-DD`，依日期倒序排列），並維持空白的 `## [未發布]` 區塊供後續使用。
  - 變更項目以人類易讀的繁體中文敘述撰寫（禁止直接貼上原始 `git log`），依類型分類於 `### 新增`、`### 變更`、`### 棄用`、`### 移除`、`### 修復`、`### 安全性`（僅保留本次有項目的分類）。

## 九、Web 唯讀模式與「系統維運」頁顯示規則
- 未來在「系統維運」頁（`/ops`）內新增或維護的功能，一律**僅於非唯讀模式（`EVA_READONLY=false`）下才能顯示**。
- 唯讀模式（`EVA_READONLY=true` / `--readonly`）下，前端必須隱藏所有維運與管理分頁／操作按鈕（例如待識別轉正、搬移任務、NAS 掃描、線上熱備份、入庫等），且對應之後端 API 一律強制回傳 `403 Forbidden`。
