# Design System: 小姐姐狂想曲（Miss Rhapsody Archive）雙風格設計系統總覽

本文件由 Stitch MCP 實際生成之兩套視覺設計稿（共 2 個 Stitch 專案、4 張涵蓋桌面居中／行動端／摺疊平板與亮暗雙模式的設計畫面）經視覺審核與 HTML Token 解析後提取彙整，作為「小姐姐狂想曲」影片查詢系統的單一設計真相來源（Source of Truth）。

- **風格一（預設）：極簡溫潤治癒美學（Serene Tactile Sanctuary）**
  - **Project ID:** `projects/15755706507048701916`
  - 完整規格請見：[DESIGN-style1-healing.md](file:///vol1/1000/Share/AGY/Eva/.stitch/DESIGN-style1-healing.md)
- **風格二（建議）：絲絨映畫典藏誌（Velvet Cinema Atelier）**
  - **Project ID:** `projects/6710354871882922948`
  - 完整規格請見：[DESIGN-style2-velvet.md](file:///vol1/1000/Share/AGY/Eva/.stitch/DESIGN-style2-velvet.md)

---

## 1. Visual Theme & Atmosphere
「小姐姐狂想曲」同時內建兩套可一鍵即時切換、且各自完整支援 **淺色 / 深色** 雙模式的美學皮膚，讓使用者能在「放鬆療癒瀏覽」與「劇院典藏檢索」間自由切換：

| 維度 | 風格一：極簡溫潤治癒美學（Healing） | 風格二：絲絨映畫典藏誌（Velvet Atelier） |
| :--- | :--- | :--- |
| **情緒與氛圍** | 溫潤、靜謐、有機觸感、零壓迫呼吸留白 | 獨立映畫院、藝廊畫冊、俐落高資訊密度 |
| **淺色基底** | 晨霧奶白 Morning Mist (`#F6F4EF`) | 典藏象牙紙 Archival Ivory (`#FAF6F0`) |
| **深色基底** | 深夜助眠深藍黑 Midnight Sleep (`#0D111A`) | 天鵝絨黑曜 Velvet Obsidian (`#100E12`) |
| **幾何圓角** | 28px 超圓潤有機大圓角 + 藥丸膠囊 | 14px 建築感微圓角 + 1px 髮絲描邊 |
| **代表視覺特徵** | 絲滑漸變呼吸光球 + 微擬物陶瓷觸感按鈕 | 襯線藝廊標題 + 香檳金懸停邊框點亮 |

## 2. Color Palette & Roles

### 風格一：極簡溫潤治癒美學
- **Morning Mist Cream (`#F6F4EF`)** / **Midnight Sleep Blue-Black (`#0D111A`)**：雙模式主畫布背景。
- **Warm Alabaster (`#FCFBF8`)** / **Twilight Navy (`#151B28`)**：28px 有機大圓角卡片與抽屜容器表面。
- **Warm Terracotta Clay (`#C4745A`)** / **Bioluminescent Periwinkle (`#79B8FF`)**：主強調色、作用中篩選膠囊與主 CTA 按鈕。
- **Soft Sage Mist (`#4A8B7C`)** / **Moonlit Mint (`#5CC9A7`)**：NAS 在庫狀態指示。
- **Honey Amber (`#C28B3E`)** / **Candlelight Amber (`#E5B567`)**：磁力連結數量與複製動作強調色。
- **Soft Lavender Slate (`#7B789A`)** / **Soft Rose-Violet (`#C692E8`)**：`_LTX` 清晰無碼高階標記色。

### 風格二：絲絨映畫典藏誌
- **Archival Ivory Paper (`#FAF6F0`)** / **Velvet Obsidian (`#100E12`)**：雙模式主畫布背景。
- **Pure Cotton (`#FFFFFF`)** / **Smoked Espresso (`#18151C`)**：14px 建築感封套卡片與右側檢視面板表面。
- **Cinema Vermilion (`#C43C48` / `#D94E5A`)**：主行動按鈕、選中豎條與鎖定開關。
- **Antique Bronze-Gold (`#A67C37`)** / **Champagne Gold (`#CFA968`)**：`_LTX` 標記、評分星標與懸停邊框高光。
- **Deep Jade Teal (`#177A65`)** / **Archival Emerald (`#2BA88A`)**：NAS 在庫徽章與儲存池連線狀態。

## 3. Typography Rules
- **風格一**：`Plus Jakarta Sans` + `Noto Sans TC`（溫潤無襯線主標題與正文）搭配 `JetBrains Mono`（等寬番號、日期、容量、路徑）。
- **風格二**：`Playfair Display` + `Noto Serif TC`（品牌與作品主標題襯線字體）搭配 `Inter` + `Noto Sans TC`（介面控制項）與 `JetBrains Mono`（等寬番號與技術數據）。
- **數值對齊規則**：所有番號、檔案大小、統計計數、評分與查詢耗時一律套用 `tabular-nums`。

## 4. Component Stylings
* **Buttons**：風格一採微擬物內高光＋柔和擴散陰影之陶瓷觸感鈕（按壓輕微內縮）；風格二採 `1px` 髮絲框與香檳金懸停邊框之俐落建築鈕。
* **Cards / Containers**：風格一採 `28px` 大圓角（內部封面圓角 `20px`）與柔和浮起陰影；風格二採 `14px` 微圓角、海報比例圖框與 `1px` 細邊框。
* **Inputs / Forms**：風格一採 `28px` 內凹微擬物膠囊搜尋框（上方配呼吸漸變光球）；風格二採 `10px` 精準指令輸入列（香檳金聚焦框線），兩者均內建 `/` 快捷鍵與智慧路徑偵測跳轉條。
* **Domain Badges**：清晰區分 `NAS 在庫`、`最佳磁力`、`_LTX 清晰無碼`（高於一般無碼權重）、`4K`、`_C 中字` 與 `無碼`，並遵守 `PROJECT_EVA_SPEC.md` 領域排序與視覺語意。

## 5. Layout Principles
- **電腦桌面瀏覽器居中（`≥ 1180px`）**：主舞台水平置中（風格一 `1280px`／風格二 `1320px`），保留兩側優雅呼吸邊距，搭配頂部導覽列、響應式海報網格／緊湊清單切換與右側滑出詳情抽屜。
- **平板與 Pixel Fold 11 展開大屏（`720px–1179px`）**：自動切換為 **摺疊屏友善雙欄主從工作台（左 46% 檢索清單 ＋ 右 54% 即時詳情檢視面板）**，中軸保留舒適間距，點選作品即時連動右側詳情無需反覆開關抽屜。
- **行動裝置與 Pixel Fold 11 摺疊封面屏（`< 720px`）**：單欄拇指友善卡片流、橫向可滑動快速篩選膠囊、一鍵複製路徑／磁力觸感按鈕，以及底部固定懸浮導覽列（檢索 / 路徑反查 / 轉正 / 系統）。
