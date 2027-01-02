"""SQLite3 WAL 連線管理、FTS5 同步、Storage Roots 維護與線上熱備份。"""

from __future__ import annotations

from pathlib import Path
import sqlite3
from typing import TYPE_CHECKING
from urllib.parse import quote

if TYPE_CHECKING:
    from eva.core.settings import EvaSettings


def to_sqlite_i64(val: int | None) -> int | None:
    """將無號 64 位元整數（如 SMB/CIFS st_ino > 2^63-1）無損轉為 SQLite 有號 64 位元 INTEGER。"""
    if val is None:
        return None
    u = int(val) & 0xFFFFFFFFFFFFFFFF
    return u - 0x10000000000000000 if u >= 0x8000000000000000 else u


def connect_db(
    db_path: str | Path,
    *,
    busy_timeout_ms: int = 10000,
    read_only: bool = False,
) -> sqlite3.Connection:
    """開啟啟用 foreign_keys、WAL 與 busy_timeout 的 SQLite 連線。"""
    p = Path(db_path).resolve()
    if read_only:
        if not p.exists():
            raise FileNotFoundError(f"找不到資料庫：{p}")
        uri = f"file:{quote(str(p))}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=busy_timeout_ms / 1000.0)
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA busy_timeout = {int(busy_timeout_ms)};")
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=busy_timeout_ms / 1000.0)
    conn.row_factory = sqlite3.Row
    conn.execute(f"PRAGMA busy_timeout = {int(busy_timeout_ms)};")
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA temp_store = MEMORY;")
    return conn


def ensure_storage_roots(conn: sqlite3.Connection, settings: EvaSettings) -> dict[str, int]:
    """確保 JCD_AVS 與 EVA_COVERS 已註冊；容器內通用掛載路徑（/app/*）不覆寫 DB 內既有的真實主機路徑。"""
    avs_path = str(settings.avs_root)
    is_container_avs = avs_path == "/app/avs" or avs_path.startswith("/app/avs/")
    row = conn.execute(
        "SELECT root_id, nas_linux_path FROM storage_roots WHERE root_code = 'JCD_AVS'"
    ).fetchone()
    if row and row["nas_linux_path"] != avs_path and not (is_container_avs and row["nas_linux_path"]):
        conn.execute(
            """
            UPDATE storage_roots
            SET nas_linux_path = ?, smb_unc_path = ?, macos_smb_path = ?
            WHERE root_code = 'JCD_AVS'
            """,
            (avs_path, settings.avs_smb_unc, settings.avs_macos_smb),
        )

    cover_path = str(settings.cover_dir)
    is_container_cover = cover_path == "/app/covers" or cover_path.startswith("/app/covers/")
    cov_row = conn.execute(
        "SELECT root_id, nas_linux_path FROM storage_roots WHERE root_code = 'EVA_COVERS'"
    ).fetchone()
    if cov_row is None:
        conn.execute(
            """
            INSERT INTO storage_roots (
                root_code, display_name, nas_linux_path, smb_unc_path, macos_smb_path,
                pool_group, is_active, is_legacy, notes
            ) VALUES (?, ?, ?, NULL, NULL, ?, 1, 0, ?)
            """,
            (
                "EVA_COVERS",
                "本機封面庫 (AVS)",
                cover_path,
                "eva_covers",
                "本機長開封面原圖與縮圖根目錄（與 SPA AVS 相同目錄結構）",
            ),
        )
    elif cov_row["nas_linux_path"] != cover_path and not (is_container_cover and cov_row["nas_linux_path"]):
        conn.execute(
            "UPDATE storage_roots SET nas_linux_path = ? WHERE root_code = 'EVA_COVERS'",
            (cover_path,),
        )

    # 註冊額外獨立集群儲存池（如 JCD_FC2、未來 JCD_VR 等）
    for er in getattr(settings, "extra_roots", ()):
        er_path = str(er.nas_linux_path)
        is_container_er = er_path.startswith("/app/")
        existing_er = conn.execute(
            "SELECT root_id, nas_linux_path FROM storage_roots WHERE root_code = ?",
            (er.root_code,),
        ).fetchone()
        if existing_er is None:
            conn.execute(
                """
                INSERT INTO storage_roots (
                    root_code, display_name, nas_linux_path, smb_unc_path, macos_smb_path,
                    pool_group, is_active, is_legacy, notes
                ) VALUES (?, ?, ?, ?, ?, ?, 1, 0, ?)
                """,
                (
                    er.root_code,
                    er.display_name,
                    er_path,
                    er.smb_unc_path,
                    er.macos_smb_path,
                    er.pool_group,
                    f"獨立集群（prefix={er.code_prefix or '-'}）",
                ),
            )
        elif not (is_container_er and existing_er["nas_linux_path"]):
            conn.execute(
                """
                UPDATE storage_roots
                SET display_name = ?, nas_linux_path = ?, smb_unc_path = ?, macos_smb_path = ?, pool_group = ?
                WHERE root_code = ?
                """,
                (
                    er.display_name,
                    er_path,
                    er.smb_unc_path,
                    er.macos_smb_path,
                    er.pool_group,
                    er.root_code,
                ),
            )

    return {
        str(r["root_code"]): int(r["root_id"])
        for r in conn.execute("SELECT root_code, root_id FROM storage_roots")
    }


def ensure_transfer_jobs_table(conn: sqlite3.Connection) -> None:
    """建立永久留存的搬移任務紀錄表（transfer_jobs）與查詢索引。"""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS transfer_jobs (
            job_id            INTEGER PRIMARY KEY AUTOINCREMENT,
            job_type          TEXT NOT NULL DEFAULT 'intake',
            video_id          INTEGER REFERENCES videos(video_id) ON DELETE SET NULL,
            canonical_code    TEXT NOT NULL,
            source_paths_json TEXT NOT NULL,
            target_root_code  TEXT NOT NULL,
            target_dir_rel    TEXT NOT NULL,
            cleanup_source    INTEGER NOT NULL DEFAULT 1 CHECK (cleanup_source IN (0, 1)),
            status            TEXT NOT NULL
                              CHECK (status IN ('queued', 'running', 'completed', 'failed', 'interrupted')),
            phase             TEXT,
            total_files       INTEGER NOT NULL DEFAULT 0,
            completed_files   INTEGER NOT NULL DEFAULT 0,
            total_bytes       INTEGER NOT NULL DEFAULT 0,
            transferred_bytes INTEGER NOT NULL DEFAULT 0,
            current_file      TEXT,
            speed_mbps        REAL,
            duration_sec      REAL,
            cover_action      TEXT,
            result_summary    TEXT,
            error_message     TEXT,
            files_detail_json TEXT,
            created_at        TEXT NOT NULL,
            started_at        TEXT,
            finished_at       TEXT
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_transfer_jobs_status_created ON transfer_jobs(status, created_at DESC)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_transfer_jobs_code ON transfer_jobs(canonical_code)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_transfer_jobs_video_id ON transfer_jobs(video_id)"
    )
    conn.commit()


def mark_stale_transfer_jobs_interrupted(conn: sqlite3.Connection, now_str: str) -> int:
    """啟動時將上次服務重啟遺留的 queued / running 任務標記為 interrupted，防止永遠卡死。"""
    ensure_transfer_jobs_table(conn)
    cur = conn.execute(
        """
        UPDATE transfer_jobs
        SET status = 'interrupted',
            phase = '已中斷',
            finished_at = ?,
            error_message = COALESCE(error_message, '服務重啟中斷，請確認檔案狀態後重新入庫')
        WHERE status IN ('queued', 'running')
        """,
        (now_str,),
    )
    conn.commit()
    return int(cur.rowcount or 0)


def sync_video_fts(conn: sqlite3.Connection, video_id: int) -> None:
    """增量同步單筆作品至 videos_fts（已合併之舊 video_id 會被移除）。"""
    conn.execute("DELETE FROM videos_fts WHERE video_id = ?", (video_id,))
    row = conn.execute(
        """
        SELECT
            v.video_id,
            COALESCE(v.canonical_code, '') AS canonical_code,
            COALESCE((
                SELECT GROUP_CONCAT(alias_code, ',')
                FROM (
                    SELECT DISTINCT alias_code
                    FROM video_code_aliases a
                    WHERE a.video_id = v.video_id
                    ORDER BY alias_code
                )
            ), '') AS code_aliases,
            COALESCE(v.title, '') AS title,
            COALESCE(va.actors, '') AS actors,
            COALESCE(v.maker, '') AS maker,
            COALESCE(v.director, '') AS director
        FROM videos v
        LEFT JOIN v_video_actors_agg va ON va.video_id = v.video_id
        WHERE v.video_id = ? AND v.merged_into_video_id IS NULL
        """,
        (video_id,),
    ).fetchone()
    if row:
        conn.execute(
            """
            INSERT INTO videos_fts (
                video_id, canonical_code, code_aliases, title, actors, maker, director
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row["video_id"],
                row["canonical_code"],
                row["code_aliases"],
                row["title"],
                row["actors"],
                row["maker"],
                row["director"],
            ),
        )


def sync_location_fts(conn: sqlite3.Connection, location_id: int) -> None:
    """增量同步單筆實體位置至 locations_fts。"""
    conn.execute("DELETE FROM locations_fts WHERE location_id = ?", (location_id,))
    row = conn.execute(
        """
        SELECT
            location_id,
            video_id,
            COALESCE(relative_path, '') AS relative_path,
            COALESCE(raw_linux_path, '') AS raw_linux_path,
            COALESCE(raw_smb_path, '') AS raw_smb_path
        FROM physical_locations
        WHERE location_id = ?
        """,
        (location_id,),
    ).fetchone()
    if row:
        conn.execute(
            """
            INSERT INTO locations_fts (
                location_id, video_id, relative_path, raw_linux_path, raw_smb_path
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                row["location_id"],
                row["video_id"],
                row["relative_path"],
                row["raw_linux_path"],
                row["raw_smb_path"],
            ),
        )


def rebuild_all_fts(conn: sqlite3.Connection) -> tuple[int, int]:
    """完整重建 videos_fts 與 locations_fts，回傳 (videos_fts_cnt, locations_fts_cnt)。"""
    conn.execute("DELETE FROM videos_fts")
    conn.execute(
        """
        INSERT INTO videos_fts (
            video_id, canonical_code, code_aliases, title, actors, maker, director
        )
        SELECT
            v.video_id,
            COALESCE(v.canonical_code, ''),
            COALESCE((
                SELECT GROUP_CONCAT(alias_code, ',')
                FROM (
                    SELECT DISTINCT alias_code
                    FROM video_code_aliases a
                    WHERE a.video_id = v.video_id
                    ORDER BY alias_code
                )
            ), ''),
            COALESCE(v.title, ''),
            COALESCE(va.actors, ''),
            COALESCE(v.maker, ''),
            COALESCE(v.director, '')
        FROM videos v
        LEFT JOIN v_video_actors_agg va ON va.video_id = v.video_id
        WHERE v.merged_into_video_id IS NULL
        """
    )
    v_cnt = int(conn.execute("SELECT COUNT(*) FROM videos_fts").fetchone()[0])

    conn.execute("DELETE FROM locations_fts")
    conn.execute(
        """
        INSERT INTO locations_fts (
            location_id, video_id, relative_path, raw_linux_path, raw_smb_path
        )
        SELECT
            location_id,
            video_id,
            COALESCE(relative_path, ''),
            COALESCE(raw_linux_path, ''),
            COALESCE(raw_smb_path, '')
        FROM physical_locations
        """
    )
    l_cnt = int(conn.execute("SELECT COUNT(*) FROM locations_fts").fetchone()[0])
    return v_cnt, l_cnt


def backup_db(src_path: str | Path, dst_path: str | Path) -> int:
    """使用 SQLite Online Backup API 進行 WAL 運作中無鎖熱備份，回傳備份檔案位元組數。"""
    src = Path(src_path).resolve()
    dst = Path(dst_path).resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(dst.suffix + ".tmp")
    if tmp.exists():
        tmp.unlink()
    src_conn = connect_db(src, read_only=True)
    dst_conn = sqlite3.connect(str(tmp))
    try:
        src_conn.backup(dst_conn)
        chk = dst_conn.execute("PRAGMA quick_check").fetchone()[0]
        if chk != "ok":
            raise RuntimeError(f"備份完整性檢查失敗：{chk}")
    finally:
        dst_conn.close()
        src_conn.close()
    tmp.replace(dst)
    return dst.stat().st_size


def ensure_media_streams_table(conn: sqlite3.Connection) -> None:
    """確保 media_streams 影片編碼探測快取表存在（僅於可寫連線呼叫）。"""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS media_streams (
            file_id INTEGER PRIMARY KEY REFERENCES media_files(file_id) ON DELETE CASCADE,
            size_bytes INTEGER,
            mtime_ns INTEGER,
            container_format TEXT,
            duration_sec REAL,
            bitrate_kbps INTEGER,
            width INTEGER,
            height INTEGER,
            video_codec TEXT,
            video_profile TEXT,
            pix_fmt TEXT,
            fps REAL,
            audio_codec TEXT,
            audio_channels INTEGER,
            audio_sample_rate INTEGER,
            play_strategy TEXT,
            probe_status TEXT NOT NULL DEFAULT 'ok',
            probe_error TEXT,
            probed_at TEXT NOT NULL
        )
        """
    )


def ensure_series_translations_table(conn: sqlite3.Connection) -> None:
    """確保 series_translations 系列繁體中文對照表存在（僅於可寫連線呼叫）。"""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS series_translations (
            series_name TEXT PRIMARY KEY,
            name_zh     TEXT NOT NULL,
            updated_at  TEXT NOT NULL,
            provider    TEXT NOT NULL DEFAULT 'manual'
        )
        """
    )
    cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(series_translations)").fetchall()}
    if "provider" not in cols:
        conn.execute(
            "ALTER TABLE series_translations ADD COLUMN provider TEXT NOT NULL DEFAULT 'manual'"
        )


def ensure_video_favorite_columns(conn: sqlite3.Connection) -> None:
    """確保 videos 表包含我的最愛欄位（is_favorite / favorited_at）與部分索引（僅於可寫連線呼叫）。"""
    cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(videos)").fetchall()}
    if "is_favorite" not in cols:
        conn.execute(
            "ALTER TABLE videos ADD COLUMN is_favorite INTEGER NOT NULL DEFAULT 0 CHECK (is_favorite IN (0, 1))"
        )
    if "favorited_at" not in cols:
        conn.execute("ALTER TABLE videos ADD COLUMN favorited_at TEXT")
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_videos_favorite
        ON videos(favorited_at DESC, video_id DESC)
        WHERE is_favorite = 1
        """
    )
