"""「小姐姐狂想曲」核心查詢與管理服務層（EvaService）。

完整實作 PROJECT_EVA_SPEC.md 定義的業務邏輯與 mv.db 領域不變量：
- 二階段高速索引搜尋（EXISTS + FTS5 trigram + 精準番號置頂 + 頁面批次水合）
- 作品完整詳情（自動跟隨合併作品、三系統路徑、實體位置與遷移時間軸、_LTX 優先磁力）
- 人工編輯與 Metadata 鎖定保護（同步 videos_fts）
- 舊路徑反查（locations_fts + LIKE fallback）
- 待識別轉正預覽、轉正合併與安全檔案搬移（Append-Only Provenance）
- 封面縮圖冷熱分離代理（優先 EVA_COVERS、防路徑穿越、ETag / 304 快取）
- NAS 增量掃描背景排程與 SQLite WAL 線上熱備份
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import hashlib
import mimetypes
from pathlib import Path, PurePosixPath
import re
import sqlite3
import threading
import time
from typing import Any

from eva.core.db import backup_db, connect_db, sync_location_fts, sync_video_fts
from eva.core.logger import EvaLogger, now_file_ts
from eva.core.normalizer import (
    choose_non_duplicate_relpath,
    compact_alias_key,
    compute_coded_target_dir,
    normalize_code,
)
from eva.core.path_resolver import (
    PathResolver,
    derive_container_mount_prefix,
    is_storage_root_mounted,
    normalize_relpath,
    resolve_runtime_root_path,
)
from eva.core.settings import EvaSettings, load_settings
from eva.services.intake import (
    TransferJobManager,
    get_transfer_job as _get_transfer_job,
    list_transfer_jobs as _list_transfer_jobs,
    preview_video_intake,
)
from eva.services.pilot_online import (
    PilotImportManager,
    fetch_cover_preview_bytes,
    lookup_pilot_metadata_candidates,
    search_pilot_online,
)
from eva.services.thumbs import (
    build_thumb_cache_path,
    clamp_thumb_width,
    generate_webp_thumb,
    is_thumb_fresh,
    pillow_available,
    resolve_cover_source_path,
)


def _escape_fts5_phrase(token: str) -> str:
    """安全跳脫 FTS5 trigram 查詢字串，避免雙引號與語法字元觸發錯誤。"""
    cleaned = token.replace('"', '""').strip()
    return f'"{cleaned}"'


def _escape_like(token: str) -> str:
    return token.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class EvaService:
    """對接 mv.db 的執行緒安全服務層（每次請求建立短生命週期 SQLite 連線）。"""

    def __init__(self, settings: EvaSettings | None = None, *, readonly: bool | None = None) -> None:
        self.settings = settings or load_settings()
        self.readonly = bool(self.settings.readonly if readonly is None else readonly)
        self._scan_lock = threading.Lock()
        self._scan_running = False
        self._scan_started_at: str | None = None
        self._scan_last_result: dict[str, Any] | None = None
        self._scan_last_error: str | None = None
        self.transfer_jobs = TransferJobManager(self.settings, readonly=self.readonly)
        self.pilot_imports = PilotImportManager(self.settings, readonly=self.readonly)

    def _require_writable(self) -> None:
        if self.readonly:
            raise PermissionError("目前為唯讀查詢模式，已停用管理與寫入操作")

    def _connect(self, *, read_only: bool = True) -> sqlite3.Connection:
        return connect_db(
            self.settings.db_path,
            busy_timeout_ms=self.settings.busy_timeout_ms,
            read_only=read_only,
        )

    # ------------------------------------------------------------------
    # 健康檢查與系統總覽統計
    # ------------------------------------------------------------------
    def get_health(self) -> dict[str, Any]:
        return {
            "status": "ok",
            "app": "小姐姐狂想曲",
            "db": str(self.settings.db_path),
            "db_exists": self.settings.db_path.is_file(),
            "readonly": self.readonly,
            "downloaders": {
                "aria2": bool(self.settings.aria2_rpc_url and self.settings.aria2_rpc_secret),
                "lite115": bool(self.settings.lite115_mcp_url and self.settings.lite115_auth_header),
            },
        }

    def get_overview_stats(self) -> dict[str, Any]:
        conn = self._connect(read_only=True)
        try:
            def scalar(sql: str) -> int:
                return int(conn.execute(sql).fetchone()[0] or 0)

            counts = {
                "total_videos": scalar(
                    "SELECT COUNT(*) FROM videos WHERE merged_into_video_id IS NULL"
                ),
                "coded_videos": scalar(
                    "SELECT COUNT(*) FROM videos WHERE merged_into_video_id IS NULL AND code_status = 'coded'"
                ),
                "unidentified_videos": scalar(
                    "SELECT COUNT(*) FROM videos WHERE merged_into_video_id IS NULL AND code_status = 'unidentified'"
                ),
                "uncoded_videos": scalar(
                    "SELECT COUNT(*) FROM videos WHERE merged_into_video_id IS NULL AND code_status = 'uncoded'"
                ),
                "code_only_videos": scalar(
                    "SELECT COUNT(*) FROM videos WHERE merged_into_video_id IS NULL AND (title IS NULL OR TRIM(title) = '')"
                ),
                "locked_videos": scalar(
                    "SELECT COUNT(*) FROM videos WHERE merged_into_video_id IS NULL AND is_metadata_locked = 1"
                ),
                "in_stock_videos": scalar(
                    """
                    SELECT COUNT(DISTINCT v.video_id) FROM videos v
                    JOIN media_files m ON m.video_id = v.video_id
                    WHERE v.merged_into_video_id IS NULL AND m.asset_type = 'video' AND m.status = 'present'
                    """
                ),
                "nas_video_files": scalar(
                    "SELECT COUNT(*) FROM media_files WHERE asset_type = 'video' AND status = 'present'"
                ),
                "nas_cover_files": scalar(
                    "SELECT COUNT(*) FROM media_files WHERE asset_type IN ('cover', 'fanart') AND status = 'present'"
                ),
                "nas_total_bytes": scalar(
                    "SELECT COALESCE(SUM(size_bytes), 0) FROM media_files WHERE asset_type = 'video' AND status = 'present'"
                ),
                "with_magnet_videos": scalar(
                    """
                    SELECT COUNT(DISTINCT v.video_id) FROM videos v
                    JOIN magnets mg ON mg.video_id = v.video_id
                    WHERE v.merged_into_video_id IS NULL
                    """
                ),
                "total_magnets": scalar("SELECT COUNT(*) FROM magnets"),
                "ltx_magnets": scalar("SELECT COUNT(*) FROM magnets WHERE is_ltx = 1"),
                "ch_sub_videos": scalar(
                    """
                    SELECT COUNT(*) FROM videos v
                    WHERE v.merged_into_video_id IS NULL AND (
                        EXISTS (SELECT 1 FROM media_files m WHERE m.video_id = v.video_id AND m.asset_type = 'video' AND m.status = 'present' AND m.is_ch_sub = 1)
                        OR EXISTS (SELECT 1 FROM magnets mg WHERE mg.video_id = v.video_id AND mg.has_ch_sub = 1)
                    )
                    """
                ),
                "total_actors": scalar("SELECT COUNT(*) FROM actors"),
                "total_locations": scalar("SELECT COUNT(*) FROM physical_locations"),
                "active_locations": scalar(
                    "SELECT COUNT(*) FROM physical_locations WHERE location_state = 'active'"
                ),
                "historical_locations": scalar(
                    "SELECT COUNT(*) FROM physical_locations WHERE location_state != 'active'"
                ),
                "total_transitions": scalar("SELECT COUNT(*) FROM location_transitions"),
            }

            roots_rows = conn.execute(
                """
                SELECT
                    r.root_id, r.root_code, r.display_name, r.nas_linux_path,
                    r.smb_unc_path, r.macos_smb_path, r.pool_group,
                    r.is_active, r.is_legacy, r.notes,
                    (SELECT COUNT(*) FROM media_files m WHERE m.storage_root_id = r.root_id AND m.status = 'present') AS present_files,
                    (SELECT COUNT(*) FROM media_files m WHERE m.storage_root_id = r.root_id AND m.asset_type = 'video' AND m.status = 'present') AS present_videos
                FROM storage_roots r
                ORDER BY r.is_active DESC, r.is_legacy ASC, r.root_id ASC
                """
            ).fetchall()
            jcd_db_path = next(
                (str(r["nas_linux_path"]) for r in roots_rows if str(r["root_code"]).upper() == "JCD_AVS"),
                None,
            )
            mount_prefix_map = derive_container_mount_prefix(jcd_db_path, self.settings.avs_root)
            storage_roots = []
            for r in roots_rows:
                d = dict(r)
                runtime_path = resolve_runtime_root_path(
                    str(r["root_code"]),
                    str(r["nas_linux_path"]),
                    avs_root=self.settings.avs_root,
                    cover_dir=self.settings.cover_dir,
                    extra_roots=self.settings.extra_roots,
                    mount_prefix_map=mount_prefix_map,
                )
                d["mounted"] = is_storage_root_mounted(
                    runtime_path,
                    expected_files=int(r["present_files"] or 0),
                )
                storage_roots.append(d)

            recent_runs = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT run_id, runner_type, target, started_at, finished_at, status,
                           items_scanned, items_added, items_updated, items_moved, error_count
                    FROM ingestion_runs
                    ORDER BY run_id DESC
                    LIMIT 10
                    """
                ).fetchall()
            ]
            db_size = self.settings.db_path.stat().st_size if self.settings.db_path.exists() else 0
            return {
                "counts": counts,
                "storage_roots": storage_roots,
                "recent_runs": recent_runs,
                "db_size_bytes": db_size,
            }
        finally:
            conn.close()

    def get_top_actors(self, *, q: str = "", limit: int = 30) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit or 30), 100))
        conn = self._connect(read_only=True)
        try:
            params: list[Any] = []
            where = ""
            if q.strip():
                like = f"%{_escape_like(q.strip())}%"
                where = "WHERE a.canonical_name LIKE ? ESCAPE '\\'"
                params.append(like)
            params.append(limit)
            rows = conn.execute(
                f"""
                SELECT a.actor_id, a.canonical_name, COUNT(va.video_id) AS video_count
                FROM actors a
                JOIN video_actors va ON va.actor_id = a.actor_id
                JOIN videos v ON v.video_id = va.video_id AND v.merged_into_video_id IS NULL
                {where}
                GROUP BY a.actor_id
                ORDER BY video_count DESC, a.canonical_name ASC
                LIMIT ?
                """,
                params,
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # 二階段高速搜尋
    # ------------------------------------------------------------------
    def search_videos(
        self,
        *,
        q: str = "",
        date_from: str = "",
        date_to: str = "",
        stock: str = "all",
        has_magnet: str = "",
        code_status: str = "",
        root_code: str = "",
        is_ch_sub: bool = False,
        is_4k: bool = False,
        is_uncensored: bool = False,
        is_ltx: bool = False,
        multi_file: bool = False,
        code_only: bool = False,
        has_cover: bool = False,
        code_prefix: str = "",
        actor: str = "",
        sort: str = "release_desc",
        page: int = 1,
        page_size: int = 24,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        page = max(1, int(page or 1))
        page_size = max(1, min(int(page_size or 24), 100))

        stock = (stock or "all").strip().lower()
        if stock not in ("all", "review", "in_stock", "magnet_only", "both", "none"):
            raise ValueError(f"無效的 stock 篩選值：{stock}")

        if sort not in (
            "release_desc",
            "release_asc",
            "updated_desc",
            "updated_asc",
            "code_asc",
            "code_desc",
            "size_desc",
            "size_asc",
            "rating_desc",
            "rating_asc",
        ):
            sort = "release_desc"

        where_clauses: list[str] = ["v.merged_into_video_id IS NULL"]
        params: list[Any] = []

        # 關鍵字多詞 AND，詞內 OR 匹配（番號別名 / 正規化番號 / 演員 / FTS5 trigram 或短詞 LIKE）
        q_clean = (q or "").strip()
        exact_code_boost = ""
        if q_clean:
            tokens = [tok for tok in re.split(r"\s+", q_clean) if tok]
            if len(tokens) == 1:
                exact_code_boost = normalize_code(tokens[0])
            for tok in tokens:
                norm_tok = normalize_code(tok)
                compact_tok = compact_alias_key(tok)
                like_tok = f"%{_escape_like(tok)}%"
                union_parts: list[str] = []
                if norm_tok:
                    union_parts.append("SELECT video_id FROM videos WHERE canonical_code = ?")
                    params.append(norm_tok)
                if compact_tok:
                    union_parts.append(
                        "SELECT video_id FROM video_code_aliases WHERE normalized_alias = ?"
                    )
                    params.append(compact_tok)
                if len(tok) >= 3:
                    union_parts.append(
                        """SELECT va.video_id FROM video_actors va
                           JOIN actor_aliases aa ON aa.actor_id = va.actor_id
                           WHERE aa.alias_name LIKE ? ESCAPE '\\'"""
                    )
                    params.append(like_tok)
                    union_parts.append(
                        "SELECT video_id FROM videos_fts WHERE videos_fts MATCH ?"
                    )
                    params.append(_escape_fts5_phrase(tok))
                else:
                    union_parts.append(
                        "SELECT video_id FROM video_code_aliases WHERE alias_code LIKE ? ESCAPE '\\'"
                    )
                    params.append(like_tok)
                    union_parts.append(
                        """SELECT va.video_id FROM video_actors va
                           JOIN actors ac ON ac.actor_id = va.actor_id
                           WHERE ac.canonical_name LIKE ? ESCAPE '\\'"""
                    )
                    params.append(like_tok)
                    union_parts.append(
                        """SELECT va.video_id FROM video_actors va
                           JOIN actor_aliases aa ON aa.actor_id = va.actor_id
                           WHERE aa.alias_name LIKE ? ESCAPE '\\'"""
                    )
                    params.append(like_tok)
                    union_parts.append(
                        "SELECT video_id FROM videos WHERE title LIKE ? ESCAPE '\\' OR COALESCE(maker, '') LIKE ? ESCAPE '\\' OR COALESCE(director, '') LIKE ? ESCAPE '\\'"
                    )
                    params.extend([like_tok, like_tok, like_tok])

                where_clauses.append("v.video_id IN (" + " UNION ".join(union_parts) + ")")

        if date_from.strip():
            where_clauses.append("v.release_date IS NOT NULL AND v.release_date >= ?")
            params.append(date_from.strip())
        if date_to.strip():
            where_clauses.append("v.release_date IS NOT NULL AND v.release_date <= ?")
            params.append(date_to.strip())

        has_stock_expr = (
            "EXISTS (SELECT 1 FROM media_files mf WHERE mf.video_id = v.video_id AND mf.asset_type = 'video' AND mf.status = 'present')"
        )
        has_mag_expr = "EXISTS (SELECT 1 FROM magnets mg WHERE mg.video_id = v.video_id)"
        has_cover_expr = """(
            EXISTS (SELECT 1 FROM media_files mf WHERE mf.video_id = v.video_id AND mf.asset_type IN ('cover', 'fanart') AND mf.status = 'present')
            OR EXISTS (SELECT 1 FROM video_sources vs WHERE vs.video_id = v.video_id AND vs.cover_url IS NOT NULL AND TRIM(vs.cover_url) != '')
        )"""

        if stock == "review":
            cutoff_date = (
                datetime.now(timezone(timedelta(hours=8))) - timedelta(days=30)
            ).strftime("%Y-%m-%d")
            where_clauses.append(
                f"NOT {has_stock_expr} AND {has_mag_expr} AND {has_cover_expr} AND v.created_at IS NOT NULL AND substr(v.created_at, 1, 10) >= ?"
            )
            params.append(cutoff_date)
        elif stock == "in_stock":
            where_clauses.append(has_stock_expr)
        elif stock == "magnet_only":
            where_clauses.append(f"NOT {has_stock_expr} AND {has_mag_expr}")
        elif stock == "both":
            where_clauses.append(f"{has_stock_expr} AND {has_mag_expr}")
        elif stock == "none":
            where_clauses.append(f"NOT {has_stock_expr} AND NOT {has_mag_expr}")

        hm = (has_magnet or "").strip().lower()
        if hm in ("1", "true", "yes"):
            where_clauses.append(has_mag_expr)
        elif hm in ("0", "false", "no"):
            where_clauses.append(f"NOT {has_mag_expr}")

        if code_status.strip():
            cs = code_status.strip().lower()
            if cs not in ("coded", "unidentified", "uncoded"):
                raise ValueError(f"無效的 code_status：{cs}")
            where_clauses.append("v.code_status = ?")
            params.append(cs)

        if root_code.strip():
            where_clauses.append(
                """EXISTS (
                    SELECT 1 FROM media_files mf
                    JOIN storage_roots sr ON sr.root_id = mf.storage_root_id
                    WHERE mf.video_id = v.video_id AND mf.status = 'present' AND sr.root_code = ?
                )"""
            )
            params.append(root_code.strip())

        if is_ch_sub:
            where_clauses.append(
                """(
                    EXISTS (SELECT 1 FROM media_files mf WHERE mf.video_id = v.video_id AND mf.asset_type = 'video' AND mf.status = 'present' AND mf.is_ch_sub = 1)
                    OR EXISTS (SELECT 1 FROM magnets mg WHERE mg.video_id = v.video_id AND mg.has_ch_sub = 1)
                )"""
            )
        if is_4k:
            where_clauses.append(
                """(
                    EXISTS (SELECT 1 FROM media_files mf WHERE mf.video_id = v.video_id AND mf.asset_type = 'video' AND mf.status = 'present' AND mf.is_4k = 1)
                    OR EXISTS (SELECT 1 FROM magnets mg WHERE mg.video_id = v.video_id AND mg.is_4k = 1)
                )"""
            )
        if is_uncensored:
            where_clauses.append(
                """(
                    EXISTS (SELECT 1 FROM media_files mf WHERE mf.video_id = v.video_id AND mf.asset_type = 'video' AND mf.status = 'present' AND mf.is_uncensored = 1)
                    OR EXISTS (SELECT 1 FROM magnets mg WHERE mg.video_id = v.video_id AND mg.is_uncensored = 1)
                )"""
            )
        if is_ltx:
            where_clauses.append(
                """(
                    EXISTS (SELECT 1 FROM media_files mf WHERE mf.video_id = v.video_id AND mf.asset_type = 'video' AND mf.status = 'present' AND mf.is_ltx = 1)
                    OR EXISTS (SELECT 1 FROM magnets mg WHERE mg.video_id = v.video_id AND mg.is_ltx = 1)
                )"""
            )
        if multi_file:
            where_clauses.append(
                "(SELECT COUNT(*) FROM media_files mf WHERE mf.video_id = v.video_id AND mf.asset_type = 'video' AND mf.status = 'present') > 1"
            )
        if code_only:
            where_clauses.append("(v.title IS NULL OR TRIM(v.title) = '')")
        if has_cover:
            where_clauses.append(has_cover_expr)
        if code_prefix.strip():
            pfx = code_prefix.strip().upper()
            where_clauses.append(
                """v.video_id IN (
                    SELECT video_id FROM videos
                    WHERE merged_into_video_id IS NULL
                      AND UPPER(COALESCE(canonical_code, '')) LIKE ? ESCAPE '\\'
                    UNION
                    SELECT mf.video_id FROM media_files mf
                    JOIN storage_roots sr ON sr.root_id = mf.storage_root_id
                    WHERE mf.status = 'present'
                      AND UPPER(sr.root_code) IN (?, ?)
                )"""
            )
            params.extend([f"{_escape_like(pfx)}%", pfx, f"JCD_{pfx}"])

        if actor.strip():
            where_clauses.append(
                """EXISTS (
                    SELECT 1 FROM video_actors va
                    JOIN actors ac ON ac.actor_id = va.actor_id
                    LEFT JOIN actor_aliases aa ON aa.actor_id = ac.actor_id
                    WHERE va.video_id = v.video_id
                      AND (ac.canonical_name = ? COLLATE NOCASE OR aa.alias_name = ? COLLATE NOCASE)
                )"""
            )
            params.extend([actor.strip(), actor.strip()])

        where_sql = " AND ".join(where_clauses)

        order_parts: list[str] = []
        order_params: list[Any] = []
        if exact_code_boost:
            order_parts.append("CASE WHEN v.canonical_code = ? THEN 0 ELSE 1 END ASC")
            order_params.append(exact_code_boost)

        if sort == "release_desc":
            order_parts.append(
                "CASE WHEN v.release_date IS NULL OR v.release_date = '' THEN 1 ELSE 0 END ASC, v.release_date DESC, v.video_id DESC"
            )
        elif sort == "release_asc":
            order_parts.append(
                "CASE WHEN v.release_date IS NULL OR v.release_date = '' THEN 1 ELSE 0 END ASC, v.release_date ASC, v.video_id ASC"
            )
        elif sort == "updated_desc":
            order_parts.append(
                "CASE WHEN v.updated_at IS NULL OR v.updated_at = '' THEN 1 ELSE 0 END ASC, v.updated_at DESC, v.video_id DESC"
            )
        elif sort == "updated_asc":
            order_parts.append(
                "CASE WHEN v.updated_at IS NULL OR v.updated_at = '' THEN 1 ELSE 0 END ASC, v.updated_at ASC, v.video_id ASC"
            )
        elif sort == "code_asc":
            order_parts.append(
                "CASE WHEN v.canonical_code IS NULL OR TRIM(v.canonical_code) = '' THEN 1 ELSE 0 END ASC, v.canonical_code ASC, v.video_id ASC"
            )
        elif sort == "code_desc":
            order_parts.append(
                "CASE WHEN v.canonical_code IS NULL OR TRIM(v.canonical_code) = '' THEN 1 ELSE 0 END ASC, v.canonical_code DESC, v.video_id DESC"
            )
        elif sort == "size_desc":
            size_expr = """COALESCE((
                    SELECT SUM(mf.size_bytes) FROM media_files mf
                    WHERE mf.video_id = v.video_id AND mf.asset_type = 'video' AND mf.status = 'present'
                ), COALESCE((
                    SELECT MAX(mg.size_bytes) FROM magnets mg WHERE mg.video_id = v.video_id
                ), 0))"""
            order_parts.append(f"CASE WHEN {size_expr} > 0 THEN 0 ELSE 1 END ASC, {size_expr} DESC, v.video_id DESC")
        elif sort == "size_asc":
            size_expr = """COALESCE((
                    SELECT SUM(mf.size_bytes) FROM media_files mf
                    WHERE mf.video_id = v.video_id AND mf.asset_type = 'video' AND mf.status = 'present'
                ), COALESCE((
                    SELECT MAX(mg.size_bytes) FROM magnets mg WHERE mg.video_id = v.video_id
                ), 0))"""
            order_parts.append(f"CASE WHEN {size_expr} > 0 THEN 0 ELSE 1 END ASC, {size_expr} ASC, v.video_id ASC")
        elif sort == "rating_desc":
            rating_expr = "(SELECT MAX(vs.rating) FROM video_sources vs WHERE vs.video_id = v.video_id)"
            order_parts.append(
                f"CASE WHEN {rating_expr} IS NULL THEN 1 ELSE 0 END ASC, {rating_expr} DESC, v.release_date DESC, v.video_id DESC"
            )
        elif sort == "rating_asc":
            rating_expr = "(SELECT MAX(vs.rating) FROM video_sources vs WHERE vs.video_id = v.video_id)"
            order_parts.append(
                f"CASE WHEN {rating_expr} IS NULL THEN 1 ELSE 0 END ASC, {rating_expr} ASC, v.release_date DESC, v.video_id ASC"
            )

        order_sql = ", ".join(order_parts)
        offset = (page - 1) * page_size

        conn = self._connect(read_only=True)
        try:
            total = int(
                conn.execute(
                    f"SELECT COUNT(*) FROM videos v WHERE {where_sql}",
                    params,
                ).fetchone()[0]
            )
            id_rows = conn.execute(
                f"""
                SELECT v.video_id
                FROM videos v
                WHERE {where_sql}
                ORDER BY {order_sql}
                LIMIT ? OFFSET ?
                """,
                [*params, *order_params, page_size, offset],
            ).fetchall()
            video_ids = [int(r["video_id"]) for r in id_rows]
            items = self._hydrate_video_cards(conn, video_ids)
        finally:
            conn.close()

        total_pages = max(1, (total + page_size - 1) // page_size) if total > 0 else 1
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
            "elapsed_ms": elapsed_ms,
        }

    def _hydrate_video_cards(
        self, conn: sqlite3.Connection, video_ids: list[int]
    ) -> list[dict[str, Any]]:
        """階段二：僅針對當前分頁的 video_ids 批次撈取關聯欄位並按原序組裝。"""
        if not video_ids:
            return []
        placeholders = ",".join("?" for _ in video_ids)
        resolver = PathResolver.from_db(conn)

        videos_by_id = {
            int(r["video_id"]): dict(r)
            for r in conn.execute(
                f"""
                SELECT video_id, code_status, canonical_code, title, original_title,
                       release_date, director, maker, series, notes,
                       metadata_source, is_metadata_locked, created_at, updated_at
                FROM videos
                WHERE video_id IN ({placeholders})
                """,
                video_ids,
            ).fetchall()
        }

        actors_by_vid: dict[int, list[str]] = {vid: [] for vid in video_ids}
        for r in conn.execute(
            f"""
            SELECT va.video_id, a.canonical_name
            FROM video_actors va
            JOIN actors a ON a.actor_id = va.actor_id
            WHERE va.video_id IN ({placeholders})
            ORDER BY va.video_id, a.actor_id
            """,
            video_ids,
        ).fetchall():
            actors_by_vid[int(r["video_id"])].append(str(r["canonical_name"]))

        media_by_vid: dict[int, list[dict[str, Any]]] = {vid: [] for vid in video_ids}
        for r in conn.execute(
            f"""
            SELECT m.file_id, m.video_id, m.asset_type, m.storage_root_id, sr.root_code,
                   sr.nas_linux_path, m.relative_path, m.filename, m.ext, m.size_bytes, m.mtime_ns,
                   m.is_primary, m.is_4k, m.is_ch_sub, m.is_uncensored, m.is_ltx, m.part_label
            FROM media_files m
            JOIN storage_roots sr ON sr.root_id = m.storage_root_id
            WHERE m.video_id IN ({placeholders}) AND m.status = 'present'
            ORDER BY m.is_primary DESC, CASE WHEN sr.root_code = 'EVA_COVERS' THEN 0 ELSE 1 END ASC, m.size_bytes DESC, m.file_id ASC
            """,
            video_ids,
        ).fetchall():
            media_by_vid[int(r["video_id"])].append(dict(r))

        loc_stats: dict[int, tuple[int, int]] = {}
        for r in conn.execute(
            f"""
            SELECT video_id,
                   COUNT(*) AS total_cnt,
                   SUM(CASE WHEN location_state != 'active' THEN 1 ELSE 0 END) AS hist_cnt
            FROM physical_locations
            WHERE video_id IN ({placeholders})
            GROUP BY video_id
            """,
            video_ids,
        ).fetchall():
            loc_stats[int(r["video_id"])] = (int(r["total_cnt"] or 0), int(r["hist_cnt"] or 0))

        trans_counts: dict[int, int] = {}
        for r in conn.execute(
            f"""
            SELECT video_id, COUNT(*) AS cnt
            FROM location_transitions
            WHERE video_id IN ({placeholders})
            GROUP BY video_id
            """,
            video_ids,
        ).fetchall():
            trans_counts[int(r["video_id"])] = int(r["cnt"] or 0)

        mag_stats: dict[int, dict[str, Any]] = {}
        for r in conn.execute(
            f"""
            SELECT video_id,
                   COUNT(*) AS magnet_count,
                   MAX(is_ltx) AS mag_has_ltx,
                   MAX(is_4k) AS mag_has_4k,
                   MAX(has_ch_sub) AS mag_has_ch_sub,
                   MAX(is_uncensored) AS mag_has_uncensored
            FROM magnets
            WHERE video_id IN ({placeholders})
            GROUP BY video_id
            """,
            video_ids,
        ).fetchall():
            mag_stats[int(r["video_id"])] = dict(r)

        best_mags: dict[int, dict[str, Any]] = {}
        for r in conn.execute(
            f"""
            SELECT video_id, info_hash, magnet_uri, dn, size_text, size_bytes,
                   is_4k, is_ltx, has_ch_sub, is_uncensored, last_seen_at
            FROM magnets
            WHERE video_id IN ({placeholders}) AND is_best_choice = 1
            """,
            video_ids,
        ).fetchall():
            best_mags[int(r["video_id"])] = dict(r)

        src_stats: dict[int, dict[str, Any]] = {}
        for r in conn.execute(
            f"""
            SELECT video_id,
                   MAX(rating) AS max_rating,
                   MAX(votes) AS max_votes,
                   GROUP_CONCAT(DISTINCT source) AS sources,
                   MAX(cover_url) AS web_cover_url
            FROM video_sources
            WHERE video_id IN ({placeholders})
            GROUP BY video_id
            """,
            video_ids,
        ).fetchall():
            src_stats[int(r["video_id"])] = dict(r)

        cards: list[dict[str, Any]] = []
        for vid in video_ids:
            v = videos_by_id.get(vid)
            if not v:
                continue
            files = media_by_vid.get(vid, [])
            vid_files = [f for f in files if f["asset_type"] == "video"]
            cov_files = [f for f in files if f["asset_type"] in ("cover", "fanart")]
            primary_video = vid_files[0] if vid_files else None
            primary_cover = cov_files[0] if cov_files else None

            nas_roots = sorted({str(f["root_code"]) for f in vid_files})
            nas_total_bytes = sum(int(f["size_bytes"] or 0) for f in vid_files)
            primary_paths = (
                resolver.render_paths(int(primary_video["storage_root_id"]), str(primary_video["relative_path"]))
                if primary_video
                else None
            )

            ms = mag_stats.get(vid) or {}
            bm = best_mags.get(vid)
            ss = src_stats.get(vid) or {}
            loc_total, loc_hist = loc_stats.get(vid, (0, 0))

            cards.append(
                {
                    "video_id": vid,
                    "code_status": v["code_status"],
                    "canonical_code": v["canonical_code"],
                    "title": v["title"] or "",
                    "release_date": v["release_date"],
                    "maker": v["maker"],
                    "director": v["director"],
                    "series": v["series"],
                    "is_metadata_locked": bool(v["is_metadata_locked"]),
                    "updated_at": v["updated_at"],
                    "actors": actors_by_vid.get(vid, []),
                    "has_nas_stock": len(vid_files) > 0,
                    "nas_video_count": len(vid_files),
                    "nas_cover_count": len(cov_files),
                    "nas_total_bytes": nas_total_bytes,
                    "nas_roots": nas_roots,
                    "nas_has_4k": any(int(f["is_4k"] or 0) == 1 for f in vid_files),
                    "nas_has_ch_sub": any(int(f["is_ch_sub"] or 0) == 1 for f in vid_files),
                    "nas_has_uncensored": any(int(f["is_uncensored"] or 0) == 1 for f in vid_files),
                    "nas_has_ltx": any(int(f["is_ltx"] or 0) == 1 for f in vid_files),
                    "primary_cover_file_id": int(primary_cover["file_id"]) if primary_cover else None,
                    "primary_cover_ver": self._compute_cover_ver(primary_cover) if primary_cover else None,
                    "primary_video_paths": primary_paths,
                    "primary_video_filename": primary_video["filename"] if primary_video else None,
                    "web_cover_url": ss.get("web_cover_url"),
                    "max_rating": ss.get("max_rating"),
                    "max_votes": ss.get("max_votes"),
                    "sources": [s for s in str(ss.get("sources") or "").split(",") if s],
                    "has_magnet": int(ms.get("magnet_count") or 0) > 0,
                    "magnet_count": int(ms.get("magnet_count") or 0),
                    "mag_has_ltx": bool(ms.get("mag_has_ltx")),
                    "mag_has_4k": bool(ms.get("mag_has_4k")),
                    "mag_has_ch_sub": bool(ms.get("mag_has_ch_sub")),
                    "mag_has_uncensored": bool(ms.get("mag_has_uncensored")),
                    "best_magnet": bm,
                    "total_location_count": loc_total,
                    "historical_location_count": loc_hist,
                    "transition_count": trans_counts.get(vid, 0),
                }
            )
        return cards

    # ------------------------------------------------------------------
    # 作品完整詳情與人工編輯
    # ------------------------------------------------------------------
    def get_video_detail(self, video_id: int) -> dict[str, Any] | None:
        conn = self._connect(read_only=True)
        try:
            merged_from: int | None = None
            cur_id = int(video_id)
            visited: set[int] = set()
            row = None
            while True:
                if cur_id in visited:
                    break
                visited.add(cur_id)
                row = conn.execute("SELECT * FROM videos WHERE video_id = ?", (cur_id,)).fetchone()
                if not row:
                    return None
                if row["merged_into_video_id"] is not None:
                    if merged_from is None:
                        merged_from = cur_id
                    cur_id = int(row["merged_into_video_id"])
                    continue
                break

            if not row:
                return None
            vid = int(row["video_id"])
            resolver = PathResolver.from_db(conn)

            aliases = [
                dict(r)
                for r in conn.execute(
                    "SELECT alias_id, alias_code, normalized_alias, alias_type, source, created_at FROM video_code_aliases WHERE video_id = ? ORDER BY alias_id",
                    (vid,),
                ).fetchall()
            ]
            actors = [
                str(r["canonical_name"])
                for r in conn.execute(
                    """
                    SELECT a.canonical_name FROM video_actors va
                    JOIN actors a ON a.actor_id = va.actor_id
                    WHERE va.video_id = ?
                    ORDER BY a.actor_id
                    """,
                    (vid,),
                ).fetchall()
            ]

            media_files: list[dict[str, Any]] = []
            for r in conn.execute(
                """
                SELECT m.*, sr.root_code, sr.display_name AS root_display_name, sr.nas_linux_path AS _nas_linux_path
                FROM media_files m
                JOIN storage_roots sr ON sr.root_id = m.storage_root_id
                WHERE m.video_id = ?
                ORDER BY
                    CASE m.status WHEN 'present' THEN 0 WHEN 'missing' THEN 1 ELSE 2 END,
                    CASE m.asset_type WHEN 'video' THEN 0 WHEN 'cover' THEN 1 WHEN 'fanart' THEN 2 WHEN 'subtitle' THEN 3 ELSE 4 END,
                    m.is_primary DESC,
                    CASE WHEN sr.root_code = 'EVA_COVERS' THEN 0 ELSE 1 END,
                    m.size_bytes DESC,
                    m.file_id ASC
                """,
                (vid,),
            ).fetchall():
                d = dict(r)
                nas_linux_path = str(d.pop("_nas_linux_path", "") or "")
                d["cover_ver"] = (
                    self._compute_cover_ver({**d, "nas_linux_path": nas_linux_path})
                    if d["asset_type"] in ("cover", "fanart")
                    else None
                )
                d["paths"] = resolver.render_paths(int(r["storage_root_id"]), str(r["relative_path"]))
                media_files.append(d)

            physical_locations: list[dict[str, Any]] = []
            loc_map: dict[int, dict[str, Any]] = {}
            for r in conn.execute(
                """
                SELECT pl.*, sr.root_code, sr.display_name AS root_display_name
                FROM physical_locations pl
                JOIN storage_roots sr ON sr.root_id = pl.storage_root_id
                WHERE pl.video_id = ?
                ORDER BY
                    CASE pl.location_state WHEN 'active' THEN 0 WHEN 'missing' THEN 1 WHEN 'moved_out' THEN 2 ELSE 3 END,
                    pl.first_seen_at DESC, pl.location_id DESC
                """,
                (vid,),
            ).fetchall():
                d = dict(r)
                d["paths"] = resolver.render_paths(int(r["storage_root_id"]), str(r["relative_path"]))
                physical_locations.append(d)
                loc_map[int(r["location_id"])] = d

            transitions: list[dict[str, Any]] = []
            for r in conn.execute(
                """
                SELECT * FROM location_transitions
                WHERE video_id = ?
                ORDER BY occurred_at DESC, transition_id DESC
                """,
                (vid,),
            ).fetchall():
                d = dict(r)
                fl = loc_map.get(int(r["from_location_id"])) if r["from_location_id"] else None
                tl = loc_map.get(int(r["to_location_id"])) if r["to_location_id"] else None
                d["from_root_code"] = fl["root_code"] if fl else None
                d["from_relative_path"] = fl["relative_path"] if fl else None
                d["from_paths"] = fl["paths"] if fl else None
                d["to_root_code"] = tl["root_code"] if tl else None
                d["to_relative_path"] = tl["relative_path"] if tl else None
                d["to_paths"] = tl["paths"] if tl else None
                transitions.append(d)

            video_sources = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT source, source_key, source_url, rating, votes, title,
                           release_date, cover_url, query_note, first_seen_at, last_seen_at
                    FROM video_sources
                    WHERE video_id = ?
                    ORDER BY rating DESC NULLS LAST, last_seen_at DESC
                    """,
                    (vid,),
                ).fetchall()
            ]

            mag_sources_map: dict[str, list[str]] = {}
            for r in conn.execute(
                """
                SELECT ms.info_hash, ms.source
                FROM magnet_sources ms
                JOIN magnets m ON m.info_hash = ms.info_hash
                WHERE m.video_id = ?
                ORDER BY ms.source
                """,
                (vid,),
            ).fetchall():
                mag_sources_map.setdefault(str(r["info_hash"]), []).append(str(r["source"]))

            magnets = []
            for r in conn.execute(
                """
                SELECT info_hash, video_id, magnet_uri, dn, size_text, size_bytes,
                       is_4k, is_ltx, has_ch_sub, is_uncensored, is_best_choice,
                       first_seen_at, last_seen_at
                FROM magnets
                WHERE video_id = ?
                ORDER BY is_best_choice DESC, is_ltx DESC, is_4k DESC, size_bytes DESC,
                         has_ch_sub DESC, last_seen_at DESC
                """,
                (vid,),
            ).fetchall():
                d = dict(r)
                d["sources"] = mag_sources_map.get(str(r["info_hash"]), [])
                magnets.append(d)

            merges = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM video_merge_log WHERE to_video_id = ? OR from_video_id = ? ORDER BY merged_at DESC",
                    (vid, vid),
                ).fetchall()
            ]

            v_dict = dict(row)
            v_dict["is_metadata_locked"] = bool(v_dict["is_metadata_locked"])
            return {
                "video": v_dict,
                "merged_from_video_id": merged_from,
                "aliases": aliases,
                "actors": actors,
                "media_files": media_files,
                "physical_locations": physical_locations,
                "transitions": transitions,
                "video_sources": video_sources,
                "magnets": magnets,
                "merges": merges,
            }
        finally:
            conn.close()

    def patch_video(self, video_id: int, payload: dict[str, Any]) -> dict[str, Any] | None:
        self._require_writable()
        from eva.core.eva_writer import EvaWriter, now_utc8_str

        if not isinstance(payload, dict):
            raise ValueError("請求主體必須為 JSON 物件")
        conn = self._connect(read_only=False)
        try:
            row = conn.execute(
                "SELECT * FROM videos WHERE video_id = ? AND merged_into_video_id IS NULL",
                (video_id,),
            ).fetchone()
            if not row:
                return None

            updates: dict[str, Any] = {}
            for col in ("title", "original_title", "release_date", "director", "maker", "series", "notes"):
                if col in payload:
                    val = payload[col]
                    if col == "title":
                        updates[col] = str(val or "").strip()
                    else:
                        s = str(val).strip() if val is not None else ""
                        updates[col] = s or None

            if "is_metadata_locked" in payload:
                updates["is_metadata_locked"] = 1 if bool(payload["is_metadata_locked"]) else 0

            if "code_status" in payload:
                new_status = str(payload["code_status"] or "").strip().lower()
                if row["code_status"] == "coded" and new_status != "coded":
                    raise ValueError("已編號作品不可透過編輯直接降級為無番號")
                if row["code_status"] != "coded" and new_status not in ("unidentified", "uncoded"):
                    raise ValueError("非編號作品僅可切換為 unidentified 或 uncoded（轉正請使用 /promote）")
                if new_status != row["code_status"]:
                    updates["code_status"] = new_status

            if updates:
                updates["updated_at"] = now_utc8_str()
                set_clause = ", ".join(f"{k} = ?" for k in updates)
                conn.execute(
                    f"UPDATE videos SET {set_clause} WHERE video_id = ?",
                    (*updates.values(), video_id),
                )

            if "actors" in payload:
                raw_actors = payload["actors"]
                if not isinstance(raw_actors, list):
                    raise ValueError("actors 必須為字串陣列")
                conn.execute("DELETE FROM video_actors WHERE video_id = ?", (video_id,))
                writer = EvaWriter(conn=conn, auto_fts=False)
                writer.upsert_actors(video_id, [str(a) for a in raw_actors])

            if "primary_cover_file_id" in payload and payload["primary_cover_file_id"] is not None:
                cov_id = int(payload["primary_cover_file_id"])
                chk = conn.execute(
                    """
                    SELECT file_id FROM media_files
                    WHERE file_id = ? AND video_id = ? AND asset_type IN ('cover', 'fanart')
                    """,
                    (cov_id, video_id),
                ).fetchone()
                if not chk:
                    raise ValueError("指定的封面檔案不屬於此作品")
                conn.execute(
                    "UPDATE media_files SET is_primary = 0 WHERE video_id = ? AND asset_type IN ('cover', 'fanart')",
                    (video_id,),
                )
                conn.execute("UPDATE media_files SET is_primary = 1 WHERE file_id = ?", (cov_id,))

            sync_video_fts(conn, video_id)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

        return self.get_video_detail(video_id)

    # ------------------------------------------------------------------
    # 舊路徑反查
    # ------------------------------------------------------------------
    def lookup_locations(self, q: str, *, limit: int = 50) -> dict[str, Any]:
        t0 = time.perf_counter()
        query = (q or "").strip()
        if not query:
            raise ValueError("請輸入要反查的路徑或檔名片段")
        limit = max(1, min(int(limit or 50), 100))

        conn = self._connect(read_only=True)
        try:
            resolver = PathResolver.from_db(conn)
            loc_ids: list[int] = []

            if len(query) >= 3:
                try:
                    fts_rows = conn.execute(
                        "SELECT location_id FROM locations_fts WHERE locations_fts MATCH ? LIMIT ?",
                        (_escape_fts5_phrase(query), limit),
                    ).fetchall()
                    loc_ids = [int(r["location_id"]) for r in fts_rows]
                except sqlite3.OperationalError:
                    loc_ids = []

            if not loc_ids:
                like_q = f"%{_escape_like(query)}%"
                like_posix = f"%{_escape_like(query.replace(chr(92), '/'))}%"
                rows = conn.execute(
                    """
                    SELECT location_id FROM physical_locations
                    WHERE relative_path LIKE ? ESCAPE '\\'
                       OR COALESCE(raw_linux_path, '') LIKE ? ESCAPE '\\'
                       OR COALESCE(raw_smb_path, '') LIKE ? ESCAPE '\\'
                    ORDER BY CASE location_state WHEN 'active' THEN 0 ELSE 1 END, first_seen_at DESC
                    LIMIT ?
                    """,
                    (like_posix, like_posix, like_q, limit),
                ).fetchall()
                loc_ids = [int(r["location_id"]) for r in rows]

            if not loc_ids:
                return {
                    "query": query,
                    "items": [],
                    "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                }

            ph = ",".join("?" for _ in loc_ids)
            loc_rows = conn.execute(
                f"""
                SELECT pl.*, sr.root_code, sr.display_name AS root_display_name,
                       v.canonical_code, v.title, v.code_status, v.release_date, v.merged_into_video_id
                FROM physical_locations pl
                JOIN storage_roots sr ON sr.root_id = pl.storage_root_id
                JOIN videos v ON v.video_id = pl.video_id
                WHERE pl.location_id IN ({ph})
                ORDER BY CASE pl.location_state WHEN 'active' THEN 0 WHEN 'moved_out' THEN 1 ELSE 2 END,
                         pl.first_seen_at DESC
                """,
                loc_ids,
            ).fetchall()

            vids = list({int(r["video_id"]) for r in loc_rows})
            vph = ",".join("?" for _ in vids)
            cur_vids_map: dict[int, list[dict[str, Any]]] = {v: [] for v in vids}
            for r in conn.execute(
                f"""
                SELECT m.file_id, m.video_id, m.storage_root_id, sr.root_code,
                       m.relative_path, m.filename, m.size_bytes, m.is_4k, m.is_ch_sub, m.is_ltx
                FROM media_files m
                JOIN storage_roots sr ON sr.root_id = m.storage_root_id
                WHERE m.video_id IN ({vph}) AND m.asset_type = 'video' AND m.status = 'present'
                ORDER BY m.is_primary DESC, m.size_bytes DESC
                """,
                vids,
            ).fetchall():
                item = dict(r)
                item["paths"] = resolver.render_paths(int(r["storage_root_id"]), str(r["relative_path"]))
                cur_vids_map[int(r["video_id"])].append(item)

            items: list[dict[str, Any]] = []
            for r in loc_rows:
                d = dict(r)
                d["paths"] = resolver.render_paths(int(r["storage_root_id"]), str(r["relative_path"]))
                d["current_nas_videos"] = cur_vids_map.get(int(r["video_id"]), [])
                items.append(d)

            return {
                "query": query,
                "items": items,
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # 待識別轉正工作台（Triage / Promote / Collect Uncoded）
    # ------------------------------------------------------------------
    def list_triage(self, *, status: str = "unidentified", page: int = 1, page_size: int = 24) -> dict[str, Any]:
        self._require_writable()
        st = (status or "unidentified").strip().lower()
        if st == "code_only":
            return self.search_videos(code_only=True, sort="updated_desc", page=page, page_size=page_size)
        if st in ("unidentified", "uncoded"):
            return self.search_videos(code_status=st, sort="updated_desc", page=page, page_size=page_size)
        raise ValueError(f"無效的 triage status：{st}")

    def preview_promote(self, video_id: int, raw_code: str) -> dict[str, Any]:
        self._require_writable()
        from eva.core.eva_writer import EvaWriter

        canon = normalize_code(raw_code)
        if not canon:
            raise ValueError("請輸入有效的標準番號")

        conn = self._connect(read_only=True)
        try:
            src = conn.execute(
                "SELECT * FROM videos WHERE video_id = ? AND merged_into_video_id IS NULL",
                (video_id,),
            ).fetchone()
            if not src:
                raise LookupError(f"找不到 video_id={video_id}")
            if src["code_status"] == "coded":
                raise ValueError("此作品已經是有番號狀態，不需轉正")

            writer = EvaWriter(conn=conn, auto_fts=False)
            target_id = writer.resolve_video_id_by_code(canon)
            merge_target = None
            if target_id is not None and target_id != video_id:
                cards = self._hydrate_video_cards(conn, [target_id])
                merge_target = cards[0] if cards else None

            target_dir_rel = compute_coded_target_dir(canon)
            jcd_row = conn.execute(
                "SELECT root_id, root_code FROM storage_roots WHERE root_code = 'JCD_AVS'"
            ).fetchone()
            dst_root_id = int(jcd_row["root_id"]) if jcd_row else 1
            dst_root_code = str(jcd_row["root_code"]) if jcd_row else "JCD_AVS"

            existing_relpaths = {
                str(r["relative_path"]).lower()
                for r in conn.execute(
                    "SELECT relative_path FROM media_files WHERE storage_root_id = ? AND status = 'present'",
                    (dst_root_id,),
                ).fetchall()
            }

            moves: list[dict[str, Any]] = []
            files = conn.execute(
                """
                SELECT m.file_id, m.asset_type, m.storage_root_id, sr.root_code, m.relative_path, m.filename, m.size_bytes
                FROM media_files m
                JOIN storage_roots sr ON sr.root_id = m.storage_root_id
                WHERE m.video_id = ? AND m.status = 'present'
                ORDER BY m.file_id
                """,
                (video_id,),
            ).fetchall()
            for f in files:
                # 封面維持於本機 EVA_COVERS；影片與字幕等歸檔至 JCD_AVS
                is_cover = f["asset_type"] in ("cover", "fanart")
                dest_code = "EVA_COVERS" if is_cover else dst_root_code
                dst_rel = choose_non_duplicate_relpath(target_dir_rel, str(f["filename"]), existing_relpaths)
                existing_relpaths.add(dst_rel.lower())
                moves.append(
                    {
                        "file_id": int(f["file_id"]),
                        "asset_type": f["asset_type"],
                        "src_root_code": f["root_code"],
                        "src_relative_path": f["relative_path"],
                        "dst_root_code": dest_code,
                        "dst_relative_path": dst_rel,
                        "size_bytes": f["size_bytes"],
                    }
                )

            return {
                "source_video_id": video_id,
                "canonical_code": canon,
                "will_merge": merge_target is not None,
                "merge_target": merge_target,
                "target_dir_rel": target_dir_rel,
                "dst_root_code": dst_root_code,
                "moves": moves,
            }
        finally:
            conn.close()

    def execute_promote(
        self,
        video_id: int,
        raw_code: str,
        *,
        perform_disk_move: bool = False,
        note: str | None = None,
    ) -> dict[str, Any]:
        self._require_writable()
        from eva.core.eva_writer import EvaWriter, now_utc8_str
        from eva.core.file_ops import compute_quick_hash, safe_move_file

        plan = self.preview_promote(video_id, raw_code)
        canon = plan["canonical_code"]
        batch_id = f"promote_{now_file_ts()}_{video_id}"
        now = now_utc8_str()

        conn = self._connect(read_only=False)
        try:
            writer = EvaWriter(conn=conn, auto_fts=False)
            resolver = PathResolver.from_db(conn)
            target_id = writer.resolve_video_id_by_code(canon)
            merged = False

            if target_id is None or target_id == video_id:
                conn.execute(
                    """
                    UPDATE videos
                    SET code_status = 'coded', canonical_code = ?, updated_at = ?
                    WHERE video_id = ?
                    """,
                    (canon, now, video_id),
                )
                writer.add_code_alias(video_id, canon, alias_type="canonical", source="web_promote")
                if raw_code.strip().upper() != canon:
                    writer.add_code_alias(video_id, raw_code.strip(), alias_type="manual", source="web_promote")
                final_video_id = video_id
            else:
                merged = True
                final_video_id = target_id
                self._merge_videos_tx(conn, writer, video_id, target_id, reason=note or f"轉正合併至 {canon}", ts=now)

            executed_moves: list[dict[str, Any]] = []
            for mv in plan["moves"]:
                file_id = int(mv["file_id"])
                dst_root = resolver.get_root(mv["dst_root_code"])
                src_root = resolver.get_root(mv["src_root_code"])
                src_path = Path(src_root.nas_linux_path) / mv["src_relative_path"]
                dst_path = Path(dst_root.nas_linux_path) / mv["dst_relative_path"]

                move_mode = "db_only"
                sha256_val = None
                qhash_val = None
                if perform_disk_move and src_path.is_file():
                    move_mode, sha256_val = safe_move_file(src_path, dst_path)
                    qhash_val = compute_quick_hash(dst_path)

                if perform_disk_move:
                    writer.record_file_move(
                        file_id=file_id,
                        new_root_id=dst_root.root_id,
                        new_rel_path=mv["dst_relative_path"],
                        action="identify_promote",
                        sha256=sha256_val,
                        quick_hash=qhash_val,
                        batch_id=batch_id,
                        evidence_source="web_promote",
                        note=note or f"轉正至 {canon}",
                        ts=now,
                    )
                executed_moves.append({**mv, "mode": move_mode})

            sync_video_fts(conn, final_video_id)
            if merged:
                sync_video_fts(conn, video_id)
            conn.commit()
            return {
                "target_video_id": final_video_id,
                "canonical_code": canon,
                "merged": merged,
                "batch_id": batch_id,
                "perform_disk_move": perform_disk_move,
                "moves": executed_moves,
            }
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _merge_videos_tx(
        self,
        conn: sqlite3.Connection,
        writer: Any,
        from_vid: int,
        to_vid: int,
        *,
        reason: str,
        ts: str,
    ) -> None:
        """在既有交易中安全合併兩個作品並遵守 physical_locations 與 magnets 唯一索引不變量。"""
        conn.execute("UPDATE media_files SET video_id = ? WHERE video_id = ?", (to_vid, from_vid))

        # 逐筆遷移 physical_locations（若目標已有相同 (location_type, root, rel) 則重定向參照後去重）
        src_locs = conn.execute(
            "SELECT * FROM physical_locations WHERE video_id = ?", (from_vid,)
        ).fetchall()
        for loc in src_locs:
            old_lid = int(loc["location_id"])
            dup = conn.execute(
                """
                SELECT location_id FROM physical_locations
                WHERE video_id = ? AND location_type = ? AND storage_root_id = ? AND relative_path = ?
                """,
                (to_vid, loc["location_type"], loc["storage_root_id"], loc["relative_path"]),
            ).fetchone()
            if dup:
                dup_lid = int(dup["location_id"])
                conn.execute("UPDATE media_files SET current_location_id = ? WHERE current_location_id = ?", (dup_lid, old_lid))
                conn.execute("UPDATE location_transitions SET from_location_id = ? WHERE from_location_id = ?", (dup_lid, old_lid))
                conn.execute("UPDATE location_transitions SET to_location_id = ? WHERE to_location_id = ?", (dup_lid, old_lid))
                conn.execute("DELETE FROM physical_locations WHERE location_id = ?", (old_lid,))
                conn.execute("DELETE FROM locations_fts WHERE location_id = ?", (old_lid,))
                sync_location_fts(conn, dup_lid)
            else:
                conn.execute("UPDATE physical_locations SET video_id = ? WHERE location_id = ?", (to_vid, old_lid))
                sync_location_fts(conn, old_lid)

        conn.execute("UPDATE location_transitions SET video_id = ? WHERE video_id = ?", (to_vid, from_vid))
        conn.execute("INSERT OR IGNORE INTO video_actors (video_id, actor_id) SELECT ?, actor_id FROM video_actors WHERE video_id = ?", (to_vid, from_vid))
        conn.execute("DELETE FROM video_actors WHERE video_id = ?", (from_vid,))
        conn.execute(
            "INSERT OR IGNORE INTO video_code_aliases (video_id, alias_code, normalized_alias, alias_type, source) SELECT ?, alias_code, normalized_alias, alias_type, source FROM video_code_aliases WHERE video_id = ?",
            (to_vid, from_vid),
        )
        conn.execute("DELETE FROM video_code_aliases WHERE video_id = ?", (from_vid,))
        conn.execute(
            "INSERT OR IGNORE INTO video_sources (video_id, source, source_key, source_url, rating, votes, title, release_date, cover_url, query_note, raw_json, first_seen_at, last_seen_at) SELECT ?, source, source_key, source_url, rating, votes, title, release_date, cover_url, query_note, raw_json, first_seen_at, last_seen_at FROM video_sources WHERE video_id = ?",
            (to_vid, from_vid),
        )
        conn.execute("DELETE FROM video_sources WHERE video_id = ?", (from_vid,))

        # 保護 uq_magnets_one_best_per_video
        conn.execute("UPDATE magnets SET is_best_choice = 0 WHERE video_id = ?", (from_vid,))
        conn.execute("UPDATE magnets SET video_id = ? WHERE video_id = ?", (to_vid, from_vid))
        writer.recompute_best_magnet(to_vid)

        conn.execute(
            "UPDATE videos SET merged_into_video_id = ?, updated_at = ? WHERE video_id = ?",
            (to_vid, ts, from_vid),
        )
        conn.execute(
            "INSERT INTO video_merge_log (from_video_id, to_video_id, reason, merged_at) VALUES (?, ?, ?, ?)",
            (from_vid, to_vid, reason, ts),
        )

    def collect_uncoded(self, *, dry_run: bool = True, perform_disk_move: bool = False) -> dict[str, Any]:
        self._require_writable()
        from eva.core.eva_writer import EvaWriter
        from eva.core.file_ops import compute_quick_hash, safe_move_file

        conn = self._connect(read_only=dry_run)
        try:
            resolver = PathResolver.from_db(conn)
            jcd = resolver.by_code.get("JCD_AVS")
            if not jcd:
                return {"dry_run": dry_run, "planned_count": 0, "moves": [], "executed": [], "batch_id": None}

            existing_relpaths = {
                str(r["relative_path"]).lower()
                for r in conn.execute(
                    "SELECT relative_path FROM media_files WHERE storage_root_id = ? AND status = 'present'",
                    (jcd.root_id,),
                ).fetchall()
            }
            rows = conn.execute(
                """
                SELECT m.file_id, m.video_id, m.storage_root_id, sr.root_code, m.relative_path, m.filename, m.size_bytes
                FROM media_files m
                JOIN videos v ON v.video_id = m.video_id
                JOIN storage_roots sr ON sr.root_id = m.storage_root_id
                WHERE v.merged_into_video_id IS NULL
                  AND v.code_status IN ('unidentified', 'uncoded')
                  AND m.asset_type = 'video'
                  AND m.status = 'present'
                  AND NOT (sr.root_code = 'JCD_AVS' AND (m.relative_path LIKE '!%' OR m.relative_path = '!'))
                ORDER BY m.file_id
                """
            ).fetchall()

            moves = []
            for r in rows:
                dst_rel = choose_non_duplicate_relpath("!", str(r["filename"]), existing_relpaths)
                existing_relpaths.add(dst_rel.lower())
                moves.append(
                    {
                        "file_id": int(r["file_id"]),
                        "video_id": int(r["video_id"]),
                        "src_root_code": r["root_code"],
                        "src_relative_path": r["relative_path"],
                        "dst_root_code": "JCD_AVS",
                        "dst_relative_path": dst_rel,
                        "size_bytes": r["size_bytes"],
                    }
                )

            if dry_run or not moves:
                return {
                    "dry_run": dry_run,
                    "planned_count": len(moves),
                    "moves": moves,
                    "executed": [],
                    "batch_id": None,
                }

            batch_id = f"collect_{now_file_ts()}"
            writer = EvaWriter(conn=conn, auto_fts=True)
            executed = []
            for mv in moves:
                src_root = resolver.get_root(mv["src_root_code"])
                src_path = Path(src_root.nas_linux_path) / mv["src_relative_path"]
                dst_path = Path(jcd.nas_linux_path) / mv["dst_relative_path"]
                mode = "db_only"
                sha = None
                qh = None
                if perform_disk_move and src_path.is_file():
                    mode, sha = safe_move_file(src_path, dst_path)
                    qh = compute_quick_hash(dst_path)
                if perform_disk_move:
                    writer.record_file_move(
                        file_id=int(mv["file_id"]),
                        new_root_id=jcd.root_id,
                        new_rel_path=mv["dst_relative_path"],
                        action="uncoded_collect",
                        sha256=sha,
                        quick_hash=qh,
                        batch_id=batch_id,
                        evidence_source="web_collect",
                    )
                executed.append({**mv, "mode": mode})
            conn.commit()
            return {
                "dry_run": False,
                "planned_count": len(moves),
                "moves": moves,
                "executed": executed,
                "batch_id": batch_id,
            }
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # 封面與縮圖安全代理（冷熱分離優先本機 EVA_COVERS）
    # ------------------------------------------------------------------
    def _compute_cover_ver(self, cover_row: dict[str, Any]) -> str | None:
        """計算封面版本指紋，供前端縮圖 URL 附加 ?v= 以精準打破瀏覽器快取。"""
        rel_raw = cover_row.get("relative_path")
        root_code = str(cover_row.get("root_code") or "")
        nas_linux_path = str(cover_row.get("nas_linux_path") or "")
        if rel_raw:
            try:
                rel = normalize_relpath(str(rel_raw))
                img_path = resolve_cover_source_path(
                    self.settings.cover_dir,
                    root_code,
                    nas_linux_path,
                    rel,
                )
                if img_path is not None:
                    st = img_path.stat()
                    return f"{st.st_size:x}-{st.st_mtime_ns:x}"
                for w in (560, 320):
                    cache_file = build_thumb_cache_path(self.settings.thumb_cache_dir, rel, w)
                    if cache_file.is_file():
                        cst = cache_file.stat()
                        return f"t-{cst.st_size:x}-{cst.st_mtime_ns:x}"
            except Exception:
                pass
        sz = int(cover_row.get("size_bytes") or 0)
        mt = int(cover_row.get("mtime_ns") or 0)
        if sz or mt:
            return f"db-{sz:x}-{mt:x}"
        return None

    def get_cover_bytes(
        self, file_id: int, *, width: int = 480
    ) -> tuple[bytes, str, str] | None:
        width = clamp_thumb_width(width)
        conn = self._connect(read_only=True)
        try:
            row = conn.execute(
                """
                SELECT m.file_id, m.asset_type, m.relative_path, sr.root_code, sr.nas_linux_path
                FROM media_files m
                JOIN storage_roots sr ON sr.root_id = m.storage_root_id
                WHERE m.file_id = ? AND m.asset_type IN ('cover', 'fanart')
                """,
                (file_id,),
            ).fetchone()
            if not row:
                return None
            rel = normalize_relpath(str(row["relative_path"]))
            root_code = str(row["root_code"])
            nas_linux_path = str(row["nas_linux_path"])
        finally:
            conn.close()

        img_path = resolve_cover_source_path(
            self.settings.cover_dir,
            root_code,
            nas_linux_path,
            rel,
        )

        # 若有預熱好的鏡像 WebP 縮圖，在唯讀模式或無原圖時直接免 Pillow 串流回傳
        cache_file: Path | None = None
        try:
            cache_file = build_thumb_cache_path(self.settings.thumb_cache_dir, rel, width)
        except Exception:
            cache_file = None

        if img_path is None:
            if cache_file is not None and cache_file.is_file():
                cst = cache_file.stat()
                etag = hashlib.sha256(f"{file_id}:{cst.st_size}:{cst.st_mtime_ns}:{width}".encode("utf-8")).hexdigest()[:20]
                return cache_file.read_bytes(), "image/webp", etag
            return None

        st = img_path.stat()
        etag_seed = f"{file_id}:{st.st_size}:{st.st_mtime_ns}:{width}"
        etag = hashlib.sha256(etag_seed.encode("utf-8")).hexdigest()[:20]

        if cache_file is not None and is_thumb_fresh(img_path, cache_file):
            return cache_file.read_bytes(), "image/webp", etag

        if pillow_available() and cache_file is not None:
            try:
                return generate_webp_thumb(img_path, cache_file, width), "image/webp", etag
            except Exception:
                pass

        mime, _ = mimetypes.guess_type(str(img_path))
        return img_path.read_bytes(), mime or "image/jpeg", etag

    # ------------------------------------------------------------------
    # 背景 NAS 增量掃描與線上熱備份
    # ------------------------------------------------------------------
    def get_scanner_status(self) -> dict[str, Any]:
        conn = self._connect(read_only=True)
        try:
            recent_scan_runs = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT run_id, runner_type, target, started_at, finished_at, status,
                           items_scanned, items_added, items_updated, items_moved, error_count, summary_json
                    FROM ingestion_runs
                    WHERE runner_type LIKE '%scan%'
                    ORDER BY run_id DESC
                    LIMIT 10
                    """
                ).fetchall()
            ]
        finally:
            conn.close()

        with self._scan_lock:
            return {
                "running": self._scan_running,
                "started_at": self._scan_started_at,
                "last_result": self._scan_last_result,
                "last_error": self._scan_last_error,
                "recent_scan_runs": recent_scan_runs,
            }

    def trigger_nas_scan(
        self,
        *,
        dry_run: bool = True,
        backfill_hash: bool = False,
        sync: bool = False,
    ) -> dict[str, Any]:
        self._require_writable()
        from eva.core.eva_writer import now_utc8_str
        from eva.services.scanner import run_scan

        with self._scan_lock:
            if self._scan_running:
                raise ValueError("目前已有 NAS 增量掃描任務正在執行中，請稍候完成")
            self._scan_running = True
            self._scan_started_at = now_utc8_str()
            self._scan_last_error = None
            started_at = self._scan_started_at

        def _worker() -> dict[str, Any]:
            logger = EvaLogger(program="eva-web-scan", min_level="info")
            self.settings.register_secrets(logger)
            try:
                rep = run_scan(
                    self.settings,
                    logger,
                    dry_run=dry_run,
                    backfill_hash=backfill_hash,
                )
                res = asdict(rep)
                with self._scan_lock:
                    self._scan_last_result = res
                    self._scan_last_error = None
                return res
            except Exception as exc:
                with self._scan_lock:
                    self._scan_last_error = f"{type(exc).__name__}: {exc}"
                raise
            finally:
                logger.close()
                with self._scan_lock:
                    self._scan_running = False

        if sync:
            result = _worker()
            return {"status": "completed", "started_at": started_at, "result": result}

        t = threading.Thread(target=_worker, name="eva-nas-scan", daemon=True)
        t.start()
        return {"status": "started", "started_at": started_at}

    def submit_magnet_download(
        self,
        *,
        tool: str,
        magnet_uri: str,
        video_id: int | None = None,
        code: str = "",
    ) -> dict[str, Any]:
        """送出單筆磁力下載至 Aria2 / 115lite（強制非唯讀且無現役 NAS 庫存）。"""
        self._require_writable()
        clean_tool = str(tool or "").strip().lower()
        if clean_tool not in ("aria2", "115lite"):
            raise ValueError(f"不支援的下載方式：{tool}")
        uri = str(magnet_uri or "").strip()
        if not uri.lower().startswith("magnet:?"):
            raise ValueError("無效的磁力連結格式（必須以 magnet:? 開頭）")

        if video_id is not None:
            conn = self._connect(read_only=True)
            try:
                cnt = int(
                    conn.execute(
                        "SELECT COUNT(*) FROM media_files WHERE video_id = ? AND asset_type = 'video' AND status = 'present'",
                        (int(video_id),),
                    ).fetchone()[0]
                    or 0
                )
            finally:
                conn.close()
            if cnt > 0:
                raise ValueError("此作品已在 NAS 在庫，不提供重複下載")

        from eva.services.downloader import submit_single_magnet

        return submit_single_magnet(
            self.settings,
            tool=clean_tool,
            magnet_uri=uri,
            code=code,
        )

    # ------------------------------------------------------------------
    # Aria2 入庫預覽、背景 FIFO 搬移佇列與 transfer_jobs 永久紀錄
    # ------------------------------------------------------------------
    def preview_intake(self, video_id: int) -> dict[str, Any]:
        self._require_writable()
        conn = self._connect(read_only=True)
        try:
            return preview_video_intake(conn, self.settings, int(video_id))
        finally:
            conn.close()

    def submit_intake(
        self,
        video_id: int,
        *,
        source_rel_paths: list[str],
        cleanup_source: bool = True,
        sync: bool = False,
    ) -> dict[str, Any]:
        self._require_writable()
        return self.transfer_jobs.submit_intake(
            int(video_id),
            source_rel_paths,
            cleanup_source=bool(cleanup_source),
            sync=bool(sync),
        )

    def list_transfer_jobs(
        self,
        *,
        q: str = "",
        status: str = "all",
        target_root: str = "",
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        self._require_writable()
        conn = self._connect(read_only=True)
        try:
            return _list_transfer_jobs(
                conn,
                q=q,
                status=status,
                target_root=target_root,
                page=page,
                page_size=page_size,
            )
        finally:
            conn.close()

    def get_transfer_job(self, job_id: int) -> dict[str, Any] | None:
        self._require_writable()
        conn = self._connect(read_only=True)
        try:
            return _get_transfer_job(conn, int(job_id))
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # JAV-Pilot 線上查詢（番號／演員）、封面代理與背景勾選匯入 DB
    # ------------------------------------------------------------------
    def pilot_search(
        self,
        *,
        mode: str = "code",
        query: str = "",
        limit: int = 30,
        source_factory: Any = None,
    ) -> dict[str, Any]:
        self._require_writable()
        conn = self._connect(read_only=True)
        try:
            return search_pilot_online(
                conn,
                self.settings,
                mode=mode,
                query=query,
                limit=limit,
                source_factory=source_factory,
            )
        finally:
            conn.close()

    def pilot_start_import(
        self,
        *,
        items: list[dict[str, Any]],
        download_cover: bool = True,
        sync: bool = False,
        source_factory: Any = None,
        cover_downloader: Any = None,
    ) -> dict[str, Any]:
        self._require_writable()
        return self.pilot_imports.start_import(
            items,
            download_cover=bool(download_cover),
            sync=bool(sync),
            source_factory=source_factory,
            cover_downloader=cover_downloader,
        )

    def pilot_get_import_task(self, task_id: str) -> dict[str, Any] | None:
        self._require_writable()
        return self.pilot_imports.get_task(str(task_id))

    def pilot_proxy_cover(self, url: str) -> tuple[bytes, str]:
        self._require_writable()
        return fetch_cover_preview_bytes(self.settings, url)

    def pilot_metadata_lookup(
        self,
        *,
        code: str,
        source_factory: Any = None,
    ) -> dict[str, Any]:
        self._require_writable()
        return lookup_pilot_metadata_candidates(
            self.settings,
            code=code,
            source_factory=source_factory,
        )

    def create_backup(self) -> dict[str, Any]:
        self._require_writable()
        from eva.core.eva_writer import now_utc8_str

        ts = now_file_ts()
        filename = f"mv_{ts}.db"
        dst = self.settings.backup_dir / filename
        size_bytes = backup_db(self.settings.db_path, dst)
        return {
            "backup_path": str(dst),
            "filename": filename,
            "size_bytes": size_bytes,
            "created_at": now_utc8_str(),
        }
