"""縮圖路徑鏡像管理、按需生成與 CLI 批次預熱服務。

快取結構遵循 AGENTS.md：
  {EVA_THUMB_CACHE_DIR}/{relative_parent}/{stem}_w{width}.webp
例：
  /vol1/1000/Share/AVS/.thumbs/S/SNOS/SNOS-535/1490442L_C_w560.webp
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from eva.core.db import connect_db
from eva.core.normalizer import normalize_code
from eva.core.path_resolver import normalize_relpath

if TYPE_CHECKING:
    from eva.core.logger import EvaLogger
    from eva.core.settings import EvaSettings

try:
    from PIL import Image as _PILImage  # type: ignore[import-not-found]
except Exception:
    _PILImage = None

DEFAULT_THUMB_WIDTHS = (320, 560, 960)


def pillow_available() -> bool:
    return _PILImage is not None


def clamp_thumb_width(width: int) -> int:
    return max(120, min(int(width or 480), 1600))


def build_thumb_cache_path(thumb_cache_dir: Path, relative_path: str, width: int) -> Path:
    """回傳與 EVA_COVERS 鏡像對應的縮圖快取路徑。"""
    w = clamp_thumb_width(width)
    rel = normalize_relpath(relative_path)
    p = PurePosixPath(rel)
    thumb_name = f"{p.stem}_w{w}.webp"
    rel_thumb = p.parent / thumb_name if str(p.parent) not in ("", ".") else PurePosixPath(thumb_name)

    base = thumb_cache_dir.resolve()
    target = (base / str(rel_thumb)).resolve()
    target.relative_to(base)
    return target


def is_thumb_fresh(src_path: Path, cache_file: Path) -> bool:
    """確認縮圖快取已存在且不舊於原圖。"""
    if not cache_file.is_file():
        return False
    try:
        return cache_file.stat().st_mtime_ns >= src_path.stat().st_mtime_ns and cache_file.stat().st_size > 0
    except OSError:
        return False


def generate_webp_thumb(src_path: Path, cache_file: Path, width: int, *, quality: int = 84) -> bytes:
    """使用 Pillow 產生等比例 WebP 縮圖並寫入鏡像快取路徑（原子替換）。"""
    if _PILImage is None:
        raise RuntimeError("目前 Python 環境未安裝 Pillow，無法產生 WebP 縮圖（Docker 映像已內建）。")
    w = clamp_thumb_width(width)
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = cache_file.with_suffix(".webp.tmp")
    try:
        with _PILImage.open(src_path) as im:
            if im.mode not in ("RGB", "RGBA"):
                im = im.convert("RGB")
            if im.width > w:
                new_h = max(1, int(im.height * (w / float(im.width))))
                im = im.resize((w, new_h), _PILImage.Resampling.LANCZOS)
            im.save(tmp_path, format="WEBP", quality=quality)
        tmp_path.replace(cache_file)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
    return cache_file.read_bytes()


def resolve_cover_source_path(
    cover_dir: Path,
    root_code: str,
    nas_linux_path: str,
    relative_path: str,
) -> Path | None:
    """優先從本機長開 EVA_COVERS 尋找原圖，失敗時再 fallback 原儲存池（防路徑穿越）。"""
    rel = normalize_relpath(relative_path)
    candidates: list[tuple[Path, Path]] = [(cover_dir, cover_dir / rel)]
    if root_code != "EVA_COVERS":
        base = Path(nas_linux_path)
        candidates.append((base, base / rel))

    for base_dir, cand in candidates:
        try:
            base_resolved = base_dir.resolve()
            cand_resolved = cand.resolve()
            cand_resolved.relative_to(base_resolved)
        except Exception:
            continue
        if cand_resolved.is_file():
            return cand_resolved
    return None


@dataclass
class ThumbsReport:
    dry_run: bool
    widths: list[int] = field(default_factory=list)
    covers_scanned: int = 0
    generated: int = 0
    skipped_fresh: int = 0
    skipped_missing_src: int = 0
    bytes_written: int = 0
    errors: int = 0


def run_build_thumbs(
    settings: EvaSettings,
    logger: EvaLogger,
    *,
    dry_run: bool = True,
    widths: tuple[int, ...] = DEFAULT_THUMB_WIDTHS,
    limit: int | None = None,
    force: bool = False,
    code: str | None = None,
) -> ThumbsReport:
    """預先批次產生 mv.db 內所有本機封面的鏡像 WebP 縮圖快取。"""
    clean_widths = sorted({clamp_thumb_width(w) for w in widths if w > 0})
    if not clean_widths:
        raise ValueError("至少需要指定一個有效的縮圖寬度")

    rep = ThumbsReport(dry_run=dry_run, widths=clean_widths)
    if not dry_run and not pillow_available():
        logger.error("目前環境未安裝 Pillow，請改用 Docker 容器執行或安裝 pillow 套件。")
        rep.errors += 1
        return rep

    conn = connect_db(settings.db_path, busy_timeout_ms=settings.busy_timeout_ms, read_only=True)
    try:
        where = ["m.asset_type IN ('cover', 'fanart')", "m.status = 'present'"]
        params: list[object] = []
        if code:
            canon = normalize_code(code)
            where.append("v.canonical_code = ?")
            params.append(canon)

        sql = f"""
            SELECT m.file_id, v.canonical_code, m.relative_path, sr.root_code, sr.nas_linux_path
            FROM media_files m
            JOIN storage_roots sr ON sr.root_id = m.storage_root_id
            JOIN videos v ON v.video_id = m.video_id
            WHERE {' AND '.join(where)}
            ORDER BY CASE WHEN sr.root_code = 'EVA_COVERS' THEN 0 ELSE 1 END, m.file_id ASC
        """
        rows = conn.execute(sql, params).fetchall()
    finally:
        conn.close()

    limit_desc = f"（最多處理 {limit} 張縮圖不完整的原圖）" if (limit is not None and limit > 0) else ""
    logger.info(
        f"開始{'預覽' if dry_run else '批次產生'}縮圖：候選 {len(rows)} 張原圖 × 寬度 {clean_widths}{limit_desc}（目錄：{settings.thumb_cache_dir}）"
    )

    processed_incomplete = 0
    for row in rows:
        if limit is not None and limit > 0 and processed_incomplete >= limit:
            break

        rep.covers_scanned += 1
        rel = str(row["relative_path"])
        src_path = resolve_cover_source_path(
            settings.cover_dir,
            str(row["root_code"]),
            str(row["nas_linux_path"]),
            rel,
        )
        if src_path is None:
            rep.skipped_missing_src += 1
            logger.debug(f"找不到封面原圖，跳過：{rel}")
            continue

        # 先判斷此原圖有哪些寬度尚缺或過期（--limit 僅計算縮圖不完整的原圖）
        pending_widths: list[tuple[int, Path]] = []
        for w in clean_widths:
            try:
                cache_file = build_thumb_cache_path(settings.thumb_cache_dir, rel, w)
            except Exception as exc:
                rep.errors += 1
                logger.error(f"縮圖路徑非法（{rel}）：{exc}")
                continue

            if not force and is_thumb_fresh(src_path, cache_file):
                rep.skipped_fresh += 1
            else:
                pending_widths.append((w, cache_file))

        if not pending_widths:
            continue

        processed_incomplete += 1
        for w, cache_file in pending_widths:
            if dry_run:
                rep.generated += 1
                logger.debug(f"[DRY-RUN] 將產生縮圖：{cache_file}")
                continue

            try:
                data = generate_webp_thumb(src_path, cache_file, w)
                rep.generated += 1
                rep.bytes_written += len(data)
            except Exception as exc:
                rep.errors += 1
                logger.error(f"產生縮圖失敗（{rel} w={w}）：{type(exc).__name__}: {exc}")

    mb_written = rep.bytes_written / (1024 * 1024)
    logger.summary(
        f"縮圖批次處理完成（{'預覽模式' if dry_run else '正式寫入'}）",
        [
            f"快取目錄：{settings.thumb_cache_dir}",
            f"寬度規格：{', '.join(str(w) + 'px' for w in clean_widths)}",
            f"掃描原圖：{rep.covers_scanned}｜{'預計產生' if dry_run else '已產生'}：{rep.generated}｜已存在跳過：{rep.skipped_fresh}",
            f"原圖缺失跳過：{rep.skipped_missing_src}｜錯誤數：{rep.errors}"
            + ("" if dry_run else f"｜寫入大小：{mb_written:.2f} MB"),
        ],
    )
    return rep
