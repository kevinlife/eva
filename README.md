# Project Eva · Miss Rhapsody Archive

**Language:** **English** | [繁體中文](README.zh-TW.md) | [简体中文](README.zh-CN.md)

Personal media archive (`mv.db`), multi-source magnet aggregation, append-only physical location provenance tracking, and a responsive Web query system.

---

## 1. Features

### Web Query System — "Miss Rhapsody Archive" (`小姐姐狂想曲`)
- **Serene Tactile Sanctuary Theme (Light/Dark Mode)**:
  - Morning Mist Cream (`#F6F4EF`) / Midnight Sleep Blue-Black (`#0D111A`), `28px` organic rounded corners, animated breathing gradient orb, and micro-neumorphic tactile buttons.
- **Three Responsive Layouts**:
  - **Desktop (`≥ 1180px`)**: Centered wide stage (`1280px` / `1320px`) with grid/list toggle and slide-over detail drawer (`#video=<id>` deep links, `/` search focus shortcut, `Esc` to close).
  - **Tablet / Pixel Fold 11 Unfolded (`720px–1179px`)**: Fold-aware dual-pane master-detail workspace (searchable list on the left, live detail inspector on the right); leaving the split view (e.g. navigating to System Ops, changing layout, or folding the screen) automatically clears the pre-selected item so the detail drawer never pops up unexpectedly.
  - **Mobile / Pixel Fold 11 Cover (`< 720px`)**: Single-column touch-friendly cards with one-tap copy path/magnet buttons and a floating bottom navigation dock.
- **Fast Search & Filtering**:
  - SQLite FTS5 Trigram two-stage search by catalog code (including legacy aliases & compact keys), actor, Chinese/Japanese title, maker, release date range, and storage pool.
  - Quick filters: **`All`**, **`Review`** (default — added within the last 30 days inclusive, with magnet links, cover, and no active NAS stock), **`In Stock`**, **`Magnet Only`**, **`Stock + Magnet`**, **`No Stock`**.
  - Bidirectional sorting: 5-field selector (**Release Date**, **Rating**, **Size**, **Updated**, **Code**) paired with an ascending/descending toggle icon button (10 backend sort orders total, keeping missing dates/ratings/0 B sizes/uncoded works last).
  - Streamlined navigation: top bar removes the 4 center route tabs (brand logo returns home, right-side button opens **System Ops**, or **Archive Stats** in read-only mode); **System Ops** integrates **Overview**, **Hot Queries**, **Transfer Jobs**, and **Online Search** via tabs (`?tab=overview|hot|jobs|online`, management features hidden in read-only mode, single-tab bar hidden when read-only), and the mobile bottom dock is simplified to **Search** and **System Ops**. **Overview** stacks three consistent action rows below the 5×2 KPI grid (non-read-only only): **Player Engine**, **Traditional Chinese Series Mapping** (**`Fill Untranslated Series`**), and **Online DB Backup** (showing the last backup timestamp and size from the latest `.db` file in `EVA_BACKUP_DIR`), displays **Total Magnets** as the 10th KPI tile, and automatically re-checks storage-root mount status and stats every time you enter or return to **Overview**. Storage root mount status sorts pools alphabetically by `root_code`, collapses offline/unmounted pools by default (expandable), adds an **`Aria2` Inbox Monitor** (`ARIA2_INBOX`, non-read-only only, `/app/inbox` with `rslave` propagation and `EVA_HOST_INBOX_DIR` passthrough), and maps host paths inside Docker containers while excluding empty unmounted placeholder directories.
  - **Hot Queries (`?tab=hot`, non-read-only only)**: consolidates **Hot Actors**, **Hot Makers**, **Hot Series**, and **Hot Code Prefixes** pill rankings with `Top 30 / 60 / 100` switching (default `60`) and live keyword filtering (`/api/ops/hot-facets`, returns `403` in read-only mode). Series display as **`Original (Traditional Chinese)`** using the `series_translations` table (`scripts/import_series_translations.py`, 380 entries) and support searching by either Japanese or Chinese keywords; unmapped future series fall back cleanly to the original name. When `EVA_AUTO_TRANSLATE_SERIES=true` (default), newly written series from `enrich`, `fetch`, Online Search import, or `PATCH /api/videos/<id>` are automatically translated via keyless public endpoints (`clients5.google.com` batch + MyMemory fallback, `INSERT OR IGNORE` preserving manual entries), and **System Ops → Overview** provides a manual **`Fill Untranslated Series`** button (`POST /api/ops/series/translate`). Clicking any pill navigates home to **All Works**, clears any typed search keyword, and applies exact filtering (`/api/search` now supports `maker` and `series` filters and tighter prefix boundary matching).
  - **Online Search & Background Import (`Online Search`, non-read-only only)**: queries JAV-Pilot live by **code** (single or batch, with automatic `FC2` source routing and full magnets), **actor** (fast list preview), **`Top New 10`** (JAVDB daily + FANZA daily), or **`Top Hot 10`** (JAVDB weekly + FANZA realtime). Automatically tags DB status (`New` / `In DB` / `In Stock`, pre-selecting `New` only), proxies external cover previews with SSRF protection (including `dmm.co.jp`), imports via lightweight background polling with optional cover download to `EVA_COVERS` + WebP thumbnails, preserves `is_metadata_locked = 1`, and records `ingestion_runs` audit entries.
  - **Single-Select Metadata Fill (`資料補齊`, non-read-only edit mode)**: inside the detail edit form, queries JAV-Pilot and presents a radio-select modal (`Merged Best` + individual sources such as JavBus/JavDB/FC2/FC2DB). Only non-empty fields from the selected candidate are filled into the draft form without overwriting existing values, notes, or lock status until saved. If the work lacks a local cover and the selected candidate has a cover URL, clicking **Apply** immediately downloads the cover into `EVA_COVERS`, registers it in `mv.db`, and pre-generates WebP thumbnails via `POST /api/videos/<id>/cover-from-url` (effective even if you later cancel saving), refreshing the preview in-place without clearing unsaved form drafts.
  - **Home Thumbnail Privacy Toggle**: the top-left circular film-orb button toggles home-page thumbnails (in-memory only, never saved to `localStorage`). Thumbnails are hidden by default with compact text-only cards and zero thumbnail requests (the right-hand split inspector on Pixel Fold / tablet unfolded home hides its cover in sync); clicking the orb illuminates a soft glow ring and restores all thumbnails. Separate detail drawers and System Ops pages always display images normally. The browser tab favicon (`/favicon.svg`) matches the gradient film-orb brand mark.
  - **One-Click Archive Intake (`Intake`, non-read-only + coded works only)**: scans `EVA_INBOX_DIR` (directories and loose files across subdirectories), blocks incomplete `.aria2`/`.part`/`.!qb`/`.tmp` downloads, moves videos/subtitles/`.nfo` with full **SHA-256 re-read verification** into `JCD_AVS` (3-tier layout) or `JCD_FC2` (flat layout for `FC2*`), separates covers into `EVA_COVERS` with WebP thumbnails, skips junk files (`.torrent`/`.url`/`.html`/`.txt`), optionally cleans up source directories, and records permanent progress & history in `transfer_jobs` via a single-worker FIFO background queue.
  - Quality & asset pills (ordered to match backend ranking logic, auto-wrapping across all viewports): **`Favorites` (`我的最愛`)** · **`High-Clarity Uncensored` (`清晰無碼` / `_LTX`) > `4K` > `Uncensored` (`無碼`) > `Chinese Sub` (`中字`) > `Has Cover` (`僅封面`) > `Multi-File` > `Code Only` > `FC2` > `Locked` (`已鎖定`)**. Activating **`Favorites`** or **`Locked`** while on the default **`Review`** tab automatically switches to **`All`** so in-stock and older works are never hidden.
  - **Single-User Favorites**: star toggle before every home card title and a one-click **`Favorite / Favorited`** pill in the detail header (`POST /api/videos/<id>/favorite`, auto-migrated `videos.is_favorite` / `favorited_at`, optimistic updates without removing cards mid-browse, never mutates `updated_at`, unaffected by metadata lock). Read-only mode keeps both filter pills and renders static stars for favorited items.
  - **One-Click Magnet Download (Non-Read-Only + No NAS Stock Only)**: magnet entries on works without active NAS files show **`Aria2 Download`** and **`115lite Download`** buttons with a confirmation modal (`POST /api/downloads/submit`, backed by read-only and in-stock guards).
  - **Online Video Streaming (Non-Read-Only Only)**: plays active NAS video files directly in the browser with 4-tier smart routing (`Direct Play` HTTP `206 Partial Content` Range streaming in 512 KB chunks → `Remux HLS` `-c:v copy` for H.264/HEVC `.mkv`/`.ts` → Intel VAAPI GPU-accelerated `h264_vaapi` transcode with automatic `libx264` CPU fallback for legacy formats like `.avi`/`.wmv`/`.rmvb` → graceful unsupported/error card with plain-text logs under `logs/eva_stream_YYYYMMDD.log`). Caches probed codec metadata and strategy in `media_streams` (auto-invalidated by `size_bytes + mtime_ns`). Includes dual lazy-loaded player engines — **`xgplayer` + `xgplayer-hls`** (default) and **native `<video>` + `hls.js`** — switchable in **System Ops → Overview** (`localStorage`), with the player modal mounted at the app root so Pixel Fold fold/unfold transitions never interrupt playback. The bottom-right corner provides a compact **`Original | 720p | 480p`** bandwidth-saving quality switcher (always defaults to **`Original`** per video, anti-upscale disabled when source resolution is lower, resumes from current playback time via FFmpeg input `-ss` with VAAPI `scale_vaapi` / `h264_vaapi -rc_mode VBR` bitrate caps and CPU `libx264` VBV fallback without overwriting the cached original strategy). The player header displays a live clickable telemetry pill (**`Bitrate · FPS · Buffer Xs`**, highlighting dropped frames when > 0, with a compact mobile bottom-bar toggle) that opens a frosted-glass **Stats for Nerds** overlay comparing live decoded/HLS vs source bitrate & FPS, dropped frames/ratio, buffer ahead & HLS bandwidth (`MB/s`), source vs playback resolution, video/audio codec details, container/file size, and stream mode/engine/cache status. Concurrent transcode sessions are capped (default `2`) with 15s heartbeats, immediate cleanup on close, and a 35s idle reaper. When a target storage root is marked offline in the cached mount snapshot, its **`Play`** button is greyed out and disabled with an `Offline` badge.
  - **Mount Snapshot, Manual Check & Simulated Toggle**: active storage roots (`is_active = 1`, including `ARIA2_INBOX`) are probed once on first load and cached in memory (with a `0.4s` CIFS/SMB TCP `445` pre-probe so offline shares never hang); page loads and video detail views never perform live I/O. **System Ops → Overview** provides a **`Mount Status Check`** button (`POST /api/ops/mounts/refresh`, clears simulated overrides), per-pool in-memory **`Online / Offline`** simulation toggles (`POST /api/ops/mounts/simulate`, non-read-only only), and a default-collapsed **`Retired Historical Pools`** section (`is_active = 0`) excluded from online/offline counts.
- **Domain Rules & Data Invariants**:
  - `_C` indicates Chinese subtitles (`is_ch_sub = 1`).
  - `_LTX` indicates high-clarity leaked uncensored releases (`is_ltx = 1`, `is_uncensored = 1`), ranked **above** standard uncensored entries for best-magnet selection.
  - **Append-Only Provenance**: `physical_locations` records are never hard-deleted; moves and removals update states and append transition events.
  - **Manual Metadata Lock**: setting `is_metadata_locked = 1` prevents automated crawlers from overwriting manual edits.
- **Cold/Hot Cover Separation & Mirrored WebP Thumbnails**:
  - Original covers are stored under `EVA_COVERS` (configured via `EVA_COVER_DIR` / `EVA_HOST_COVER_DIR`), keeping covers accessible even when the cold-storage NAS is powered off.
  - Thumbnail caches under `EVA_THUMB_CACHE_DIR` (`<cover_dir>/.thumbs/`) mirror the exact subdirectory layout (e.g. `.thumbs/S/SNOS/SNOS-535/1490442L_C_w560.webp`).
  - Thumbnail API URLs include a file-fingerprint version parameter `?v=` (`public, max-age=604800, immutable` when `?v=` is present; `public, max-age=0, must-revalidate` otherwise), ensuring upgraded covers immediately invalidate browser caches. All mobile, foldable, desktop card, and detail cover frames use a unified `3:2` ratio with `object-top` alignment to prevent head cropping.
- **Read-Only Query Mode (`EVA_READONLY=true` / `--readonly`)**:
  - All `POST`, `PATCH`, `DELETE`, `/api/ops/hot-facets`, `/api/ops/series/translate`, `/api/jobs*`, `/api/pilot/*`, `/api/videos/*/cover-from-url`, `/api/videos/*/favorite`, `/api/media/*/play-session`, `/api/media/*/stream`, and `/api/stream/*` endpoints return `403 Forbidden`.
  - The frontend automatically hides management controls (Hot Queries, Transfer Jobs, Online Search, Video Play buttons, Player Engine switch, Fill Untranslated Series button, Edit/Lock/Set Primary Cover, Online Backup) and renames System Ops to Archive Stats (showing only the stats overview without a tab bar).
  - The minimal `Stage 2 (viewer)` Docker image and `eva-viewer` package stay completely free of `ffmpeg` and `eva/services/streamer.py`.

### CLI Tool (`eva_cli.py`)
Plain-text output to `stdout` (no JSON console/log output). Supports `--logfile` with `{program}` and `{timestamp}` placeholders; `--help` never creates directories or log files.

| Command | Description |
| :--- | :--- |
| `python3 eva_cli.py stats` | Display `mv.db` health and table counts summary |
| `python3 eva_cli.py scan --dry-run \| --apply [--root CODE\|all] [--reconcile-csd-prefix PFX] [--backfill-hash]` | Incremental scan of main AVS library or standalone clusters (e.g. `JCD_FC2`), cross-pool move detection, and deletion/missing tracking |
| `python3 eva_cli.py dedup --dry-run \| --apply [--levels L1,L2]` | Tiered video deduplication (L1/L2 removable, L3 report-only, L4 multi-part protected) |
| `python3 eva_cli.py enrich [--metadata] [--cover] [--upgrade-small-covers] [--min-cover-width 400] [--code X] [--limit N] [--dry-run]` | Enrich missing metadata (`FC2` auto-queries `javdb + fc2 + fc2db` with WebP cover support), auto-upgrade `jdbstatic.com/thumbs/` → `/covers/`, download missing covers, and optionally upgrade low-resolution small covers |
| `python3 eva_cli.py fetch [tophot:10 \| topnew:10 \| id:CODE \| actors:NAME]` | Fetch magnets and metadata from JAV-Pilot into `mv.db` |
| `python3 eva_cli.py magnet id:CODE \| actors:NAME` | Query best magnets and NAS stock status |
| `python3 eva_cli.py download id:CODE \| actors:NAME[:N] [--dltool 115lite\|aria2]` | Send BestChoice magnets to downloader backend |
| `python3 eva_cli.py status [--dltool 115lite\|aria2]` | Check download task status |
| `python3 eva_cli.py recompute` | Recompute magnet flags and best choice (`_LTX` priority) |
| `python3 eva_cli.py migrate-covers --dry-run \| --apply` | Safely move original covers to `EVA_COVER_DIR` preserving structure and provenance |
| `python3 eva_cli.py thumbs --dry-run \| --apply [--widths 320,560,960] [--code X] [--limit N] [--force]` | Batch pre-generate mirrored WebP thumbnail cache |
| `python3 eva_cli.py translate-series --dry-run \| --apply [--limit N]` | Fill missing Traditional Chinese entries in `series_translations` via keyless endpoints (`INSERT OR IGNORE`) |
| `python3 eva_cli.py backup [--output PATH]` | Create an online SQLite WAL hot backup |
| `python3 eva_cli.py export-viewer [--output DIR] [--with-db] [--compact-db]` | Export a minimal read-only viewer package without crawlers, scanners, dedup, or secrets |

---

## 2. Quick Start & Configuration

### Environment Variables (Pure `.env`)
- **Development (DEV)**: Centralized env file (e.g. `<env_dir>/Eva.dev.env`, mode `0600`)
- **Production**: Fixed path `.env` at the deployment root (untracked by Git, preserved across `git pull`)
- **Template**: [.env.example](.env.example)

```bash
cp .env.example .env
chmod 600 .env
# Set EVA_HOST_COVER_DIR, EVA_HOST_AVS_ROOT, EVA_HOST_LOG_DIR to your actual host paths
# Optional standalone clusters (e.g. JCD_FC2, JCD_VR): configure EVA_EXTRA_ROOTS and EVA_ROOT_<CODE>_*
```

### Docker Compose Production Deployment (Full Management Edition)
```bash
cd /path/to/prod/Eva
docker compose up -d --build
```
- `docker-compose.yml` uses generic container paths (`/app/data`, `/app/backups`, `/app/covers`, `/app/avs`, `/app/inbox`, `/app/javpilot`, `/app/logs`) and reads host paths from `.env` (including `EVA_HOST_INBOX_DIR` for Aria2 intake and read-only `EVA_HOST_JAVPILOT_DIR` for JAV-Pilot single-source-of-truth credentials). Optional `ARIA2_*`, `LITE115_*`, and `JAV_PILOT_*` variables are also passed through from `.env`.
- For cold-storage CIFS/SMB shares that may be powered off, set `EVA_HOST_AVS_MOUNT` to the local parent mount directory and `EVA_CONTAINER_AVS_ROOT` accordingly; the bind mount uses `rslave` propagation (`read_only: false` to support archive intake moves) so the container starts cleanly even while cold storage is offline and picks it up automatically once mounted.
- Upgrade workflow: `git pull && docker compose up -d --build`
- Default host port: **`8788`** (override with `EVA_PORT`)
- Health check: `http://<HOST-IP>:8788/api/health`
- `Pillow`, `ffmpeg`, and Intel VAAPI drivers (`intel-media-va-driver-non-free` / `libva-drm2`) are pre-installed in the `runtime` image for thumbnails and hardware-accelerated transcoding.
- `docker-compose.yml` mounts `/dev/dri:/dev/dri` for Intel VAAPI GPU passthrough and passes through optional streaming variables (`EVA_STREAM_LOG_DIR`, `EVA_HLS_TMP_DIR`, `EVA_MAX_TRANSCODE_SESSIONS`, `EVA_FFMPEG_HWACCEL`, `LIBVA_DRIVER_NAME`).

```bash
# Status & logs
docker compose ps
docker compose logs -f --tail=50

# Pre-generate mirrored thumbnails (dry-run first, with host-mounted /app/logs)
docker exec eva-miss-rhapsody python3 eva_cli.py thumbs --dry-run \
  --logfile '/app/logs/{program}_thumbs_{timestamp}.log'
docker exec eva-miss-rhapsody python3 eva_cli.py thumbs --apply \
  --logfile '/app/logs/{program}_thumbs_{timestamp}.log'
```

### Standalone Launch (Zero External Dependencies)
```bash
./start_web.sh                                        # Full management mode
python3 -m eva.web.server --readonly --port 8788      # Read-only query mode
```

---

## 3. Deploying to a Separate Read-Only Query Host

Project Eva supports a **single-repo, minimal read-only viewer package** so the remote query host never receives crawlers, scanners, deduplication scripts, downloaders, or credentials.

### Option A: Without Docker (~130 KB Python code + `dist/`)
```bash
# 1. Export minimal viewer package with a clean WAL-free DB snapshot
docker exec eva-miss-rhapsody python3 eva_cli.py export-viewer \
  --output /app/data/dist-viewer \
  --with-db --compact-db

# 2. Sync dist-viewer/ and pre-generated .thumbs/ to the query host
#    (recommended: transfer mv.db to a .tmp file and atomically rename)
# 3. Run on the query host (pure Python 3.11 stdlib, no Pillow needed)
cd dist-viewer
python3 viewer_server.py --port 8788
```

### Option B: With Docker (Minimal `viewer` Target, No Pillow)
```bash
docker compose -f docker-compose.viewer.yml up -d --build
```
Both `data/mv.db` and `data/thumbs/` are mounted read-only (`:ro`).

---

## 4. Design System & Changelog
- Changelog (Traditional Chinese, Keep a Changelog 1.1.0): [docs/CHANGELOG.md](docs/CHANGELOG.md)
- Overview: [DESIGN.md](DESIGN.md)
- Style 1 (Serene Tactile Sanctuary): [.stitch/DESIGN-style1-healing.md](.stitch/DESIGN-style1-healing.md)
- Style 2 (Velvet Cinema Atelier): [.stitch/DESIGN-style2-velvet.md](.stitch/DESIGN-style2-velvet.md)

---

## 5. Development & Testing
```bash
# Backend & API tests (48 tests)
python3 -m unittest discover -s tests -v

# Frontend validation & build (inside web-react/)
npm install
npm run typecheck
npm run validate
npm run build
```
