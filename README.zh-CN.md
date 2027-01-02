# Project Eva · 小姐姐狂想曲

**语言：** [English](README.md) | [繁體中文](README.zh-TW.md) | **简体中文**

个人影音典藏库存（`mv.db`）、多来源磁力链接、全历程实体位置追踪与响应式 Web 查询系统。

---

## 一、功能总览

### 1. Web 查询系统「小姐姐狂想曲」
- **极简温润治愈美学（亮／暗双模式）**：
  - 晨雾奶白（`#F6F4EF`）／深夜助眠深蓝黑（`#0D111A`）、`28px` 有机大圆角、丝滑渐变呼吸光球、微拟物触感按钮。
- **三形态响应式自适应布局**：
  - **电脑桌面（`≥ 1180px`）**：水平居中宽幅舞台（`1280px`/`1320px`）＋网格／列表切换＋右侧滑出详情抽屉（支持 `#video=<id>` 深度链接、`/` 快捷搜索、`Esc` 关闭）。
  - **平板／Pixel Fold 11 展开内屏（`720px–1179px`）**：自动切换为 **双栏主从工作台**（左栏检索列表 ＋ 右栏常驻即时详情）；切页（如进入系统运维）、切换版型或折叠屏幕时自动清除双栏预选状态，避免意外弹出详情抽屉。
  - **移动设备／Pixel Fold 11 折叠封面屏（`< 720px`）**：单栏高触控卡片流、一键复制路径／最佳磁力按钮、底部悬浮导航坞。
- **高速检索与筛选**：
  - 支持番号（含旧码变体与压缩键）、演员、中日文片名、片商、发行日期区间与存储池筛选（SQLite FTS5 Trigram 二阶段查询）。
  - 快速筛选列：**`全部作品`、`审查`**（默认 — 最近 30 日（含）内入库、具备磁力链接与封面且尚未于 NAS 在库）、**`NAS 在库`、`仅磁力`、`在库＋磁力`、`无库存记录`**，以及收藏、画质与资产条件（与后端权重逻辑一致，全设备自动折行显示）：**`★ 我的最爱`** · **`清晰无码` ＞ `4K` ＞ `无码` ＞ `中字` ＞ `仅封面` ＞ `多档版本` ＞ `缺片名` ＞ `FC2` ＞ `🔒 已锁定`**（于默认「审查」下启用「我的最爱」或「已锁定」会自动切换为「全部作品」）。
  - **单人「我的最爱」**：首页各卡片标题前与详情页顶部工具栏皆提供星星／收藏切换（`POST /api/videos/<id>/favorite`，自动迁移 `videos.is_favorite` / `favorited_at`；乐观更新、防手滑暂留画面、不动 `updated_at`、不受 `is_metadata_locked` 阻挡）。只读模式保留两组筛选胶囊并仅显示静态实心星。
  - 双向排序切换：排序下拉菜单精简为 5 字段（**发行日期／评分／文件容量／更新时间／番号**），旁侧提供 **升序／降序切换图标按钮**（后端支持完整 10 组排序，空值／无评分／0 B／无番号一律置底）。
  - 精简导航与系统运维：移除顶部导航栏中央四颗分页按钮（左上角品牌标志返回首页、右侧按钮进入 **「系统运维」**，只读模式显示「典藏统计」）；「系统运维」通过分页栏（`?tab=overview|hot|jobs|online`）整合 **系统总览**、**热门查询**、**搬移任务** 与 **在线查询**（管理与运维功能一律于只读模式隐藏，只读模式仅显示单页并隐藏分页栏），移动端底部导航精简为 **「检索」** 与 **「系统运维」** 两项。**「系统总览」** 于 5×2 核心计数矩阵下方统一排列三条同规格操作列（仅非只读模式显示）：**在线播放器引擎**、**系列繁体中文对照**（**「补齐未翻译系列」**）与 **数据库在线备份**（显示 `EVA_BACKUP_DIR` 最新 `.db` 备份时间与大小），核心计数矩阵第 10 格显示 **「磁力链接总数」**，且每次进入或切换回「系统总览」时自动重检存储池挂载状态与统计。存储池列表按名称（`root_code`）顺序排列、离线存储池默认收起（可展开），并于非只读模式动态新增 **`Aria2下载池`**（`ARIA2_INBOX`）挂载监控与待入库文件数统计（`/app/inbox` 启用 `rslave` 挂载传播并透传 `EVA_HOST_INBOX_DIR`）；同时支持 Docker 容器通用路径自动映射并排除未挂载的空占位目录。
  - **热门查询（`?tab=hot`，仅非只读模式显示）**：整合 **热门演员**、**热门片商（Maker）**、**热门系列（Series）** 与 **热门番号前缀（Prefix）** 四大胶囊排行，支持 `Top 30 / 60 / 100` 切换（默认 `60`）与顶部即时关键字筛选（后端 `GET /api/ops/hot-facets` 于只读模式强制返回 `403`）。系列支持通过 `series_translations` 对照表（`scripts/import_series_translations.py`，380 笔）在热门查询、筛选标签、详情页与资料补齐窗口统一显示 **`原文（中文）`**，并支持同时以日文原名或中文关键字搜索（无译名的新系列自动仅显示原文）。启用 `EVA_AUTO_TRANSLATE_SERIES=true`（默认）时，由 `enrich`、`fetch`、在线查询导入或编辑存档写入的新系列会自动通过免密钥端点（Google 字典批量主力＋MyMemory 备用，`INSERT OR IGNORE` 不覆盖人工译文）补齐繁体中文对照，「系统运维 → 系统总览」并提供 **「补齐未翻译系列」** 手动按钮（`POST /api/ops/series/translate`）。点击任一胶囊即跳转首页「全部作品」、清除手打搜索关键字并精准筛选（`/api/search` 同步支持 `maker` 与 `series` 筛选并强化一般番号前缀边界匹配）。
  - **在线查询与后台导入（仅非只读模式显示）**：通过 JAV-Pilot 实时支持 **番号查询**（单笔／多笔，实时取磁力且 `FC2` 自动切源）、**演员查询**（快速清单预览）、**`Top New 10`**（JAVDB 有码日榜 ＋ FANZA AV 日榜）与 **`Top Hot 10`**（JAVDB 有码周榜 ＋ FANZA AV 实时榜）。结果自动比对 `mv.db` 标注「未收录／DB 已有／NAS 已在库」并默认仅勾选未收录作品；提供防盗链封面预览代理（含 SSRF 内网阻挡与 `dmm.co.jp` Referer）、轻量后台进度轮询写入 DB（默认同步下载封面至 `EVA_COVERS` 并建 WebP 缩略图），严格保护 `is_metadata_locked = 1` 并写入 `ingestion_runs` 审计记录。
  - **详情页编辑「资料补齐」（仅非只读模式编辑时显示）**：在编辑表单标题栏点击「资料补齐」，向 JAV-Pilot 实时查询并以 **方案 A**（综合最佳 ＋ 各单一来源如 JavBus／JavDB／FC2／FC2DB）提供 Radio 单选确认窗口；确认后仅将候选非空字段填入编辑草稿（保留表单原值，不动备注与锁定状态）。若作品原本缺少本地封面且候选有封面网址，按下「带入表单」将立即调用 `POST /api/videos/<id>/cover-from-url` 下载至 `EVA_COVERS`、登记 `mv.db` 并预建 WebP 缩略图（无论是否按存档皆生效，不覆盖既有封面，且就地刷新预览时保留编辑表单草稿）。
  - **首页缩略图隐私开关**：顶部导航栏左上角圆形胶卷图标可切换首页缩略图显示（纯内存状态，不写入 `localStorage`）。默认隐藏首页卡片缩略图（不发缩略图请求）并改为紧凑纯文字排版，Pixel Fold / 平板展开双栏右侧内嵌详情封面同步隐藏；点击开启后图标外围亮起柔和光晕并恢复显示图片。单独点开详情抽屉与其他页面不受影响。浏览器标签页 Favicon（`/favicon.svg`）与左上角渐变胶卷品牌图标一致。
  - **一键入库（仅非只读＋标准番号作品显示）**：详情页提供 **「入库」** 按钮与确认窗口，递归扫描 `EVA_INBOX_DIR`（含子目录与散档），检测并阻挡未完成 `.aria2`/`.part`/`.!qb`/`.tmp` 下载档；视频／字幕／`.nfo` 采用完整 **SHA-256 重读校验**搬移至 `JCD_AVS`（三层目录）或 `JCD_FC2`（`FC2` 开头扁平目录），封面分离归档至 `EVA_COVERS` 并建立 WebP 缩略图，略过 `.torrent`/`.url`/`.html`/`.txt` 等杂档且默认勾选清理来源目录／空父层；搬移采用单工 FIFO 后台队列并永久留存于 `mv.db`（`transfer_jobs`），可在 **「搬移任务」** 分页实时监控进度与查询历史逐档明细。
  - **一键磁力下载（仅非只读＋无 NAS 在库作品显示）**：磁力卡片提供 **「Aria2 下载」** 与 **「115lite 下载」** 按钮，点击先弹出二次确认窗口（`POST /api/downloads/submit` 具只读与在库双重防呆）。
  - **在线播放（串流，仅非只读模式显示）**：直接在浏览器播放 NAS 在库视频，采用四级智能分流（**原画直出** HTTP `206 Partial Content` 512 KB 分块 `Range` 拖拽 → **无损封装 Remux HLS** `-c:v copy` → **Intel VAAPI `h264_vaapi` 硬编实时转码**并支持 `libx264` CPU 自动降级 → **不支持优雅降级**并以纯文本格式记录于 `logs/eva_stream_YYYYMMDD.log`）。自动以 `media_streams` 数据表缓存视频编码与分流策略（依 `size_bytes + mtime_ns` 自动失效），详情页显示编码摘要标签。集成双懒加载播放器引擎：**`西瓜 (xgplayer + xgplayer-hls)`**（默认）与 **`原生 (<video> + hls.js)`**，可在「系统运维 → 系统总览」实时切换（存于 `localStorage`）；播放器挂载于顶层确保 Pixel Fold 折叠／展开不断流。右下角提供紧凑分段胶囊 **`原画 | 720p | 480p`**（每次开新片默认 **`原画`**、自动防升频，切换时采用 FFmpeg 输入端 `-ss` 从当前秒数续播，搭配 Intel GPU `scale_vaapi`／`h264_vaapi -rc_mode VBR` 码率封顶与 CPU `libx264` VBV 降级，且不覆盖原画缓存策略）。标头内置常驻实时遥测胶囊（**`Bitrate · FPS · 缓冲 Xs`**，有丢帧时自动警示，移动端于底栏提供精简按钮），点击可展开毛玻璃 **「详细串流统计（Stats for Nerds）」浮卡**，对照显示实时／来源码率与帧率、丢帧率、缓冲与 HLS 带宽（`MB/s`）、原始／播放分辨率、视频与音频编码细节、容器大小及串流／引擎／缓存状态；并内置转码并发上限（默认 `2` 路）、15 秒心跳续命、关窗即时释放与 35 秒闲置自动回收。目标存储库离线时，该笔 **`▶ 播放`** 按钮自动置灰并禁用。
  - **挂载快照、「挂载状态检测」与模拟开关**：现役存储池（`is_active = 1`，含 `ARIA2_INBOX`）改为首次读取检测一次并保存于内存快照（含 `0.4s` CIFS/SMB TCP `445` 预检避免离线卡死），打开网页或详情页零实时 I/O。「系统运维 → 系统总览」提供 **「挂载状态检测」** 按钮（`POST /api/ops/mounts/refresh`，清除模拟并重检）、现役池 **`在线`／`离线`** 模拟开关（`POST /api/ops/mounts/simulate`，仅内存状态、不动实体挂载），并将 `is_active = 0` 旧池收合于独立 **「已退役历史池」** 折叠栏（不计入在线／离线数）。
- **领域约定与数据不变量**：
  - `_C` 代表中文字幕（`is_ch_sub = 1`）。
  - `_LTX` 代表清晰无码流出（`is_ltx = 1` 且 `is_uncensored = 1`），**磁力最佳排序权重高于一般无码**。
  - 实体位置采用 **Append-Only Provenance**（只增不删，完整留存搬移历史与迁移时间轴）。
  - 支持人工编辑 Metadata 并锁定（`is_metadata_locked = 1`），防止被自动爬虫覆盖。
- **冷热分离封面与镜像 WebP 缩略图**：
  - 封面原图统一存放于 `EVA_COVERS`（由 `EVA_COVER_DIR` / `EVA_HOST_COVER_DIR` 指定），即使冷存储 NAS 离线仍可正常显示。
  - 缩略图缓存存放于 `EVA_THUMB_CACHE_DIR`（`<cover_dir>/.thumbs/`），维持与 `EVA_COVERS` 相同的 **镜像子目录结构**（例：`.thumbs/S/SNOS/SNOS-535/1490442L_C_w560.webp`）。
  - 缩略图 API 支持文件指纹版本参数 `?v=`（带 `?v=` 返回 `public, max-age=604800, immutable`；无 `?v=` 返回 `public, max-age=0, must-revalidate`），原图升级后浏览器立即失效更新；并统一移动／折叠／桌面卡片与详情封面为 `3:2` 比例（`object-top` 对齐防切头）。
- **只读查询模式（`EVA_READONLY=true` / `--readonly`）**：
  - 后端所有 `POST` / `PATCH` / `DELETE` 与 `/api/ops/hot-facets`、`/api/ops/series/translate`、`/api/jobs*`、`/api/pilot/*`、`/api/videos/*/cover-from-url`、`/api/videos/*/favorite`、`/api/media/*/play-session`、`/api/media/*/stream`、`/api/stream/*` 一律返回 `403 Forbidden`。
  - 前端自动隐藏「热门查询」、「搬移任务」、「在线查询」、「播放」按钮、「播放器引擎」开关、「补齐未翻译系列」按钮、「编辑／锁定／设为主封面」与「在线备份」按钮，并将「系统运维」切换为「典藏统计」（隐藏单一分页栏）。
  - 精简版 `Stage 2 (viewer)` Docker 镜像与 `eva-viewer` 查询包维持零 `ffmpeg` 与零 `eva/services/streamer.py` 依赖。

### 2. CLI 工具（`eva_cli.py`）
纯文本输出至 `stdout`；传入 `--logfile`（支持 `{program}`、`{timestamp}`）时逐行镜像写档，`--help` 绝不建立目录或写档。

| 指令 | 说明 |
| :--- | :--- |
| `python3 eva_cli.py stats` | 显示 `mv.db` 健康度与记录数摘要 |
| `python3 eva_cli.py scan --dry-run \| --apply [--root CODE\|all] [--reconcile-csd-prefix PFX] [--backfill-hash]` | 增量扫描主库或独立集群（如 `JCD_FC2`），支持跨池搬移认领与消失／missing 留痕 |
| `python3 eva_cli.py dedup --dry-run \| --apply [--levels L1,L2]` | 分层视频去重（L1/L2 可移除，L3 仅报告，L4 分段严格保护） |
| `python3 eva_cli.py enrich [--metadata] [--cover] [--upgrade-small-covers] [--min-cover-width 400] [--code X] [--limit N] [--dry-run]` | 通过多来源 Fallback 链补齐缺漏 Metadata（`FC2` 自动联合查询 `javdb + fc2 + fc2db` 并支持 WebP 封面）、自动升级 `jdbstatic.com/thumbs/` → `/covers/` 大图、下载封面，并可选重抓升级低分辨率小封面 |
| `python3 eva_cli.py fetch [tophot:10 \| topnew:10 \| id:CODE \| actors:NAME]` | 自 JAV-Pilot 抓取磁力与 Metadata 写入 `mv.db` |
| `python3 eva_cli.py magnet id:CODE \| actors:NAME` | 查询最佳磁力与 NAS 在库状态 |
| `python3 eva_cli.py download id:CODE \| actors:NAME[:N] [--dltool 115lite\|aria2]` | 将 BestChoice 磁力送出至下载器 |
| `python3 eva_cli.py status [--dltool 115lite\|aria2]` | 查询下载进度 |
| `python3 eva_cli.py recompute` | 全表重算磁力旗标与最佳磁力（`_LTX` 优先） |
| `python3 eva_cli.py migrate-covers --dry-run \| --apply` | 安全搬移封面原图至 `EVA_COVER_DIR`（保留结构与历程） |
| `python3 eva_cli.py thumbs --dry-run \| --apply [--widths 320,560,960] [--code X] [--limit N] [--force]` | 预先批量生成镜像 WebP 缩略图缓存 |
| `python3 eva_cli.py translate-series --dry-run \| --apply [--limit N]` | 扫描并通过免费端点补齐 `series_translations` 未翻译系列（`INSERT OR IGNORE`） |
| `python3 eva_cli.py backup [--output PATH]` | 执行 SQLite WAL 在线热备份 |
| `python3 eva_cli.py export-viewer [--output DIR] [--with-db] [--compact-db]` | 导出独立只读精简查询包（不含爬虫、扫描、去重与任何凭据） |

---

## 二、快速开始与配置说明

### 1. 环境变量（纯 `.env`）
- **开发环境（DEV）**：集中管理目录下的 `Eva.dev.env`（权限 `0600`）
- **正式环境（Production）**：固定放置于部署根目录下的 `.env`（未追踪文件，`git pull` 不会覆盖）
- **模板文件**：[.env.example](.env.example)

```bash
cp .env.example .env
chmod 600 .env
# 依实际环境填入 EVA_HOST_COVER_DIR、EVA_HOST_AVS_ROOT、EVA_HOST_LOG_DIR 等主机路径
# 选填独立集群（如 JCD_FC2、JCD_VR）：配置 EVA_EXTRA_ROOTS 与 EVA_ROOT_<CODE>_*
```

### 2. Docker Compose 正式部署（完整管理版）
```bash
cd /path/to/prod/Eva
docker compose up -d --build
```
- `docker-compose.yml` 内部统一使用通用容器路径（`/app/data`、`/app/backups`、`/app/covers`、`/app/avs`、`/app/inbox`、`/app/javpilot`、`/app/logs`），主机端真实路径（含入库来源 `EVA_HOST_INBOX_DIR` 与只读挂载的 `EVA_HOST_JAVPILOT_DIR`）与选填服务变量（`ARIA2_*`、`LITE115_*`、`JAV_PILOT_*`）一律由 `.env` 注入透传。
- 若冷存储为可能离线的 CIFS/SMB 挂载点，可在 `.env` 设置父层本机目录 `EVA_HOST_AVS_MOUNT` 与对应的 `EVA_CONTAINER_AVS_ROOT`；通过 `rslave` 挂载传播（开放写入以支持入库搬移）可确保冷存储关机时容器仍能正常启动，上线重新挂载后自动恢复可见。
- 日后更新正式环境：`git pull && docker compose up -d --build`
- 默认对外端口：**`8788`**（可用 `EVA_PORT` 覆写）
- 健康检查：`http://<HOST-IP>:8788/api/health`
- 容器 `runtime` 阶段已内置 `Pillow`、`ffmpeg` 与 Intel VAAPI 驱动（`intel-media-va-driver-non-free` / `libva-drm2`），支持即时／批量 WebP 缩略图与硬件加速转码。
- `docker-compose.yml` 挂载 `/dev/dri:/dev/dri` 提供 Intel VAAPI GPU 透传，并透传选填串流参数（`EVA_STREAM_LOG_DIR`、`EVA_HLS_TMP_DIR`、`EVA_MAX_TRANSCODE_SESSIONS`、`EVA_FFMPEG_HWACCEL`、`LIBVA_DRIVER_NAME`）。

```bash
# 查看状态与日志
docker compose ps
docker compose logs -f --tail=50

# 预热全库镜像缩略图（建议先 --dry-run 预览，日志写入 /app/logs 对应的主机目录）
docker exec eva-miss-rhapsody python3 eva_cli.py thumbs --dry-run \
  --logfile '/app/logs/{program}_thumbs_{timestamp}.log'
docker exec eva-miss-rhapsody python3 eva_cli.py thumbs --apply \
  --logfile '/app/logs/{program}_thumbs_{timestamp}.log'
```

### 3. 原生启动（零外部依赖）
```bash
./start_web.sh                                        # 完整管理模式
python3 -m eva.web.server --readonly --port 8788      # 只读查询模式
```

---

## 三、部署至另一台纯查询主机（Read-Only Viewer）

本项目支持「同仓共源 ＋ 独立只读精简产物」，查询机**完全不需要**携带爬虫、扫描器、去重、下载器或任何敏感凭据。

### 方式 A：查询机没有 Docker（最轻量，约 130 KB 代码 + `dist/`）
```bash
# 1. 在主机产出无 WAL 的精简查询包（--compact-db 会清理 raw_json 并 VACUUM）
docker exec eva-miss-rhapsody python3 eva_cli.py export-viewer \
  --output /app/data/dist-viewer \
  --with-db --compact-db

# 2. 将 dist-viewer/ 与预热好的 .thumbs/ 同步至查询机（mv.db 建议先传 .tmp 再原子覆盖）
# 3. 在查询机启动（纯 Python 3.11 标准库，免装 Pillow）
cd dist-viewer
python3 viewer_server.py --port 8788
```

### 方式 B：查询机有 Docker（极简 `viewer` target，无 Pillow）
```bash
docker compose -f docker-compose.viewer.yml up -d --build
```
挂载方式：`data/mv.db` 与 `data/thumbs/` 皆以 `:ro` 只读挂载。

---

## 四、设计系统与更新日志
- 更新日志（繁体中文，Keep a Changelog 1.1.0）：[docs/CHANGELOG.md](docs/CHANGELOG.md)
- 双风格设计总览：[DESIGN.md](DESIGN.md)
- 风格一（极简温润治愈美学）：[.stitch/DESIGN-style1-healing.md](.stitch/DESIGN-style1-healing.md)
- 风格二（丝绒映画典藏志）：[.stitch/DESIGN-style2-velvet.md](.stitch/DESIGN-style2-velvet.md)

---

## 五、开发与测试
```bash
# 后端与 API 测试（48 项）
python3 -m unittest discover -s tests -v

# 前端组件架构与类型检查（于 web-react/）
npm install
npm run typecheck
npm run validate
npm run build
```
