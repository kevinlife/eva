# Design System: 小姐姐狂想曲 — 極簡溫潤治癒美學（Serene Tactile Sanctuary）
**Project ID:** `projects/15755706507048701916`
**Stitch Screens:**
- Desktop Light (`Morning Mist Cream`): `projects/15755706507048701916/screens/10412dbbdf2640729bf02a1cec677e6c` (2560×3302)
- Mobile / Foldable Dark (`Midnight Sleep`): `projects/15755706507048701916/screens/f94e591d72f9406797027549818c0283` (1110×1792)

## 1. Visual Theme & Atmosphere
「極簡溫潤治癒美學（Serene Tactile Sanctuary）」為「小姐姐狂想曲」打造的是一種如晨光陶器與深夜月光般安靜、溫柔、零壓迫感的私人典藏體驗。畫面刻意保留充裕的呼吸留白，將 15,354 部影片與 21 萬筆歷史路徑的龐大資料密度，以柔和的視覺節奏與可觸摸的有機介面層次加以安撫：

- **白晝「晨霧奶白」模式**：如溫熱米白宣紙與霧面手工白陶的溫潤基底，上方浮動一顆絲滑漸變的呼吸光球（杏桃霧、鼠尾草珍珠與淡薰衣草交織），緩慢呼吸脈動（8s 週期），賦予頁面靜謐的生命力。
- **深夜「助眠深藍黑」模式**：以低眩光深邃靛藍黑為底，搭配微光月白輪廓線與深靛青呼吸光暈，保護夜間於 Pixel Fold 11、平板或桌面長時間檢索時的雙眼舒適度。

## 2. Color Palette & Roles

### 晨霧奶白淺色模式（Morning Mist Light）
- **Morning Mist Cream (`#F6F4EF`)**：全域主畫布底色，取代刺眼純白，提供柔和紙感視覺基底。
- **Pure Warm Alabaster (`#FCFBF8`)**：浮動卡片、搜尋膠囊、統計小卡與右側詳情抽屜的主表面色。
- **Soft Linen (`#EFECE4`)**：次要容器、內凹輸入區與篩選膠囊預設底色。
- **Soft Espresso Charcoal (`#23262F`)**：主要標題、影片片名與核心數據文字色。
- **Muted Pebble Gray (`#6B707D`)**：次要說明文字、片商、日期與副標題色。
- **Warm Terracotta Clay (`#C4745A`) / Deep Terracotta (`#8E4932`)**：主行動強調色（選中篩選膠囊、主掃描按鈕、作用中分頁頁碼）。
- **Soft Sage Mist (`#4A8B7C`) / Deep Sage (`#25695B`)**：NAS 在庫狀態指示燈與「NAS 在庫」徽章前景，搭配淡薄荷底（`#E4F3EE`）。
- **Honey Amber (`#C28B3E`) / Warm Ochre (`#805204`)**：磁力連結數量與一鍵複製磁力強調色，搭配淡蜂蜜底（`#FBF1DF`）。
- **Soft Lavender Slate (`#7B789A`)**：`_LTX` 清晰無碼流出專屬尊榮標記色，搭配柔紫霧底（`#EFEDF7`）。
- **Warm Sand Hairline (`#E5DFD3`)**：細微有機邊界線與分隔線。

### 深夜助眠深藍黑模式（Midnight Sleep Dark）
- **Deep Midnight Sleep Blue-Black (`#0D111A`)**：深夜低藍光護眼主畫布底色。
- **Translucent Twilight Navy (`#151B28`)**：主要作品卡片、搜尋列與底部浮動導覽塢表面色。
- **Elevated Dusk Slate (`#1C2436`)**：懸停卡片、彈出層與作用中微擬物按鈕表面色。
- **Soft Cloud Ivory (`#EEF1F7`)**：主要文字與標題色（柔和非純白，避免光暈眩光）。
- **Muted Starlight Gray (`#8D97AB`)**：次要中繼資料、檔案大小與輔助說明文字色。
- **Bioluminescent Periwinkle-Aqua (`#79B8FF`)**：夜間主操作與作用中分頁／焦點強調色。
- **Calming Moonlit Mint (`#5CC9A7`)**：NAS 在庫狀態與在線節點指示色。
- **Warm Candlelight Amber (`#E5B567`)**：精選磁力與評分提示色。
- **Soft Rose-Violet (`#C692E8`)**：`_LTX` 清晰無碼流出專屬夜光徽章色。
- **Dusk Specular Rim (`rgba(238, 241, 247, 0.08)`)**：微擬物卡片頂部邊緣高光，營造低調立體層次。

## 3. Typography Rules
- **主介面與標題字體**：`Plus Jakarta Sans` 搭配 `Noto Sans TC`（繁體中文無襯線體），字形圓潤親和。主標題採用 SemiBold 至 Bold（600–700），緊湊字距（`-0.02em`）；正文採用 Regular 至 Medium（400–500），舒適行高（`1.5`）。
- **資料與等寬字體**：`JetBrains Mono` 強制啟用 `font-variant-numeric: tabular-nums`，專用於番號（如 `SNOS-535`、`ABP-003`）、NAS 路徑、檔案容量（`10.45 GB`）、發行日期、SHA-256 與查詢耗時（`3.2 ms`），確保縱向與橫向數字精準對齊。
- **圖示系統**：`Material Symbols Outlined` 柔細筆劃（`wght 300–400`）。

## 4. Component Stylings
- **Buttons（細膩微擬物觸感按鈕）**：
  - 採用藥丸狀（`rounded-full`）或有機圓角（`16px–20px`），結合柔和左上角內高光（`inset 1px 1px 0 rgba(255,255,255,0.65)`）與溫潤擴散外陰影（`0 4px 12px -2px rgba(35,38,47,0.08)`）。
  - 深色模式下採暗夜頂部邊緣微光與按壓內凹回饋（`active:scale-[0.96]` 搭配內陰影），提供真實陶瓷按鍵般的壓感體驗。
- **Cards / Containers（有機大圓角容器）**：
  - 所有主要作品卡片、統計小卡、詳情側抽屜與底部導覽塢一律採用 **28px 超圓潤有機大圓角（`rounded-[28px]`）**。
  - 柔和浮起陰影（`0 10px 30px -10px rgba(35,38,47,0.06)`），深色模式強化內光邊框（`rim-card`），卡片內封面倒角配合內縮為 `20px` 維持同心圓角和諧感。
- **Inputs / Forms（內凹觸感搜尋膠囊）**：
  - 主搜尋欄採 `28px` 大圓角膠囊造型，帶有輕微內凹微擬物陰影，聚焦時浮現溫潤主色柔光環，右側內嵌 `/` 快捷鍵提示與智慧路徑偵測跳轉條。
- **Ambient Breathing Orb（絲滑漸變呼吸光球）**：
  - 作為核心簽名視覺元素，配置於 Hero 搜尋區背景與品牌標誌旁；採多層徑向高斯模糊漸層與 `8s–9s ease-in-out infinite` 呼吸縮放與透明度脈動，純 CSS GPU 合成加速，不干擾文字可讀性。

## 5. Layout Principles
- **桌面瀏覽器居中佈局（Desktop Centered, `≥ 1180px`）**：外層畫布滿版呈現柔和底色與呼吸光暈，內容主舞台以 `max-w-[1280px]` 水平置中，搭配左右充裕留白、上方浮動膠囊導覽列、4 欄統計卡片、3 欄作品網格與右側滑出式 28px 詳情抽屜。
- **平板與 Pixel Fold 11 展開態（Foldable Unfolded / Tablet, `720px–1179px`）**：自動切換為無遮蔽的雙欄主從檢視（左 46% 檢索列表 ＋ 右 54% 即時詳情檢視面板），保留中軸摺痕安全間距，大幅提升展開大屏瀏覽與操作效率。
- **行動裝置與 Pixel Fold 11 摺疊封面屏（Compact Mobile, `< 720px`）**：精簡頂欄、橫向可滑動篩選膠囊、單欄高觸控面積橫向縮圖卡片（附一鍵複製路徑／磁力圓形觸感鈕）以及底部懸浮 28px 膠囊導覽塢（適配安全區域 `safe-area-inset-bottom`）。
