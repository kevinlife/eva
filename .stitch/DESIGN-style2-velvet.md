# Design System: 小姐姐狂想曲 — 絲絨映畫典藏誌（Velvet Cinema Atelier）
**Project ID:** `projects/6710354871882922948`
**Stitch Screens:**
- Desktop Dark (`Velvet Obsidian Atelier`): `projects/6710354871882922948/screens/866a07c4965d4ff5840c7fb63eed1713` (2560×2084)
- Tablet / Pixel Fold 11 Light (`Archival Ivory Paper`): `projects/6710354871882922948/screens/f1276f1dfdc6494fa91bae018e37fa86` (2560×2048)

## 1. Visual Theme & Atmosphere
「絲絨映畫典藏誌（Velvet Cinema Atelier）」是為「小姐姐狂想曲」打造的建議第二風格，靈感取自 Criterion Collection 獨立藝術電影典藏庫、東京黑膠唱片行與精裝映畫圖錄。與風格一的有機療癒形成鮮明對比，本風格強調**建築感俐落線條、藝廊級高資訊密度、襯線標題儀式感與專業資料檢索精準度**：

- **暗夜「天鵝絨黑曜」模式**：如私人劇院放映室般沉穩深邃，搭配髮絲描邊與香檳金懸停點亮效果，讓每張電影封面成為暗房中唯一發光的藝術主角。
- **白晝「典藏象牙紙」模式**：如高級藝術畫冊與檔案室紙本索引，溫潤象牙紙底搭配清晰墨黑襯線標題與映畫緋紅強調條，在平板與 Pixel Fold 11 展開大屏上展現極致的閱讀銳利度與雙欄檢索效率。

## 2. Color Palette & Roles

### 天鵝絨黑曜深色模式（Velvet Obsidian Dark）
- **Deep Velvet Obsidian Charcoal (`#100E12`)**：主畫布背景，極低彩度微暖紫黑，襯托電影海報色彩飽和度。
- **Smoked Espresso Slate (`#18151C`)**：標準作品卡片、右側典藏檢視面板與篩選列背景色。
- **Elevated Gallery Charcoal (`#211D27`)**：懸停狀態卡片、表格列與次要互動元件底色。
- **Crisp Charcoal Hairline (`#2E2836`)**：建築感 `1px` 髮絲框線與中繼資料表格分隔線。
- **Warm Gallery Ivory (`#F4EFE6`)**：主標題、片名與關鍵數據高對比閱讀文字色。
- **Warm Pewter Gray (`#9D95A5`)**：副標題、標籤鍵名、片商與時間戳記輔助色。
- **Cinema Vermilion Rose (`#D94E5A`)**：主行動按鈕（「掃描入庫」）、鎖定開關與作用中狀態指示色。
- **Antique Champagne Gold (`#CFA968`)**：`_LTX` 清晰無碼高階標記、評分星標（`★ 4.56`）、分頁底線與卡片懸停邊框點亮色。
- **Archival Emerald (`#2BA88A`)**：NAS 在庫徽章與活躍儲存池節點狀態色（`JCD_AVS`、`EVA_COVERS`、`CSD_VOL02`）。

### 典藏象牙紙淺色模式（Archival Ivory Light）
- **Archival Warm Ivory Paper (`#FAF6F0`)**：溫潤典藏紙本主畫布底色。
- **Pure Cotton Card (`#FFFFFF`)**：主內容面板、檢索清單與詳情卡片底色。
- **Soft Parchment Tint (`#F2ECE2`)**：次要資訊區塊、遷移履歷底板與表頭色。
- **Warm Stone Hairline (`#E4DCD0`)**：俐落清晰的 `1px` 紙本表格與面板邊框。
- **Archival Ink Black (`#18161B`)**：印刷級高對比墨黑主文字與襯線標題色。
- **Warm Stone Gray (`#66606C`)**：輔助說明與元數據欄位標籤色。
- **Cinema Vermilion (`#C43C48`)**：選中清單左側強調條、主要操作按鈕與作用中分頁指示色。
- **Antique Bronze-Gold (`#A67C37`)**：淺色模式專調高對比古銅金，用於 `_LTX` 標記與評分徽章。
- **Deep Jade Teal (`#177A65`)**：NAS 在庫徽章與線上儲存節點識別色。

## 3. Typography Rules
- **品牌與典藏主標題字體**：`Playfair Display` 搭配 `Noto Serif TC`（繁體中文明體／襯線體），字重 500–700，微緊字距（`-0.015em`），賦予片名與「小姐姐狂想曲」品牌誌書般的典雅氣質。
- **功能導覽與正文字體**：`Inter` 搭配 `Noto Sans TC`，清晰俐落、高可讀性，適用於高密度篩選控制項與標籤。
- **資料與技術標記字體**：`JetBrains Mono` 搭配 `tabular-nums`，專用於番號徽章、檔案大小、SHA-256 校驗碼、磁力容量與 NAS 路徑。

## 4. Component Stylings
- **Buttons（俐落建築感按鈕）**：
  - 主按鈕採映畫緋紅實心填色與 `10px` 俐落圓角；次要按鈕採 `1px` 髮絲邊框透明底色，懸停時邊框點亮為古董香檳金（`#CFA968`），無厚重陰影，乾脆俐落。
- **Cards / Containers（海報封套式典藏卡片）**：
  - 採用 **14px 建築感微圓角（`rounded-[14px]`）** 與 `1px` 髮絲描邊；無過多陰影干擾，懸停時以平滑過渡點亮香檳金框線並呈現柔和底光，海報圖層覆蓋左上角等寬番號徽章與右上角金質評分膠囊。
- **Inputs / Forms（精準指令檢索列）**：
  - `10px` 圓角與 `1px` 細邊框，聚焦時以香檳金高光鎖定焦點，整合快速分段控制器與核取方塊式品質篩選列（`4K`、`_C 中字`、`_LTX 清晰無碼`）。
- **Navigation & Inspection Panels（毛玻璃頂欄與雙欄檢視）**：
  - 頂欄採半透明毛玻璃（`backdrop-blur-md`）搭配香檳金 2px 作用中分頁底線；右側典藏檢視面板以水平 `1px` 髮絲線條排布技術元數據表、儲存池節點狀態與 `_LTX` 優先磁力列表。

## 5. Layout Principles
- **桌面瀏覽器居中劇院舞台（Desktop Centered, `≥ 1180px`）**：主舞台以 `max-w-[1320px]` 水平置中，支援 4 欄海報牆或緊湊表格模式切換，點擊作品平滑滑出右側典藏檢視面板，頁尾整合查詢延遲遙測與儲存池在線狀態列。
- **平板與 Pixel Fold 11 展開雙欄（Foldable Dual-Pane, `720px–1179px`）**：專為摺疊展開屏最佳化，左 46% 檢索列表（附緋紅選中豎條）與右 54% 即時詳情檢視器並排呈現，免反覆開啟關閉抽屜即可快速連貫瀏覽整批典藏。
- **行動裝置與摺疊封面屏（Compact Mobile, `< 720px`）**：精準壓縮頁首、單欄海報卡片與底部俐落線性導覽列，維持高對比與清晰觸控目標。
