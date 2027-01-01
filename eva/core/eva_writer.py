"""Project Eva 統一交易寫入 SDK（供爬蟲、掃描器、去重與補完服務共用）。

核心保護：
- 尊重 videos.is_metadata_locked = 1（不覆蓋人工鎖定之主表 Metadata）。
- 實體位置 physical_locations 只增不刪（Append-Only Provenance）。
- magnets 寫入時固定先設 is_best_choice = 0，完成後統一重算最佳磁力。
- _LTX（清晰無碼流出）排序優先權高於一般無碼，且必標記 is_uncensored = 1。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path, PurePosixPath
import sqlite3
from typing import Any, Iterable

from eva.core.db import connect_db, sync_location_fts, sync_video_fts, to_sqlite_i64
from eva.core.normalizer import (
    compact_alias_key,
    detect_chinese_sub,
    detect_uncensored,
    extract_dn,
    normalize_code,
    parse_filename_signals,
)
from eva.core.path_resolver import PathResolver, normalize_relpath

TZ_UTC8 = timezone(timedelta(hours=8))


def now_utc8_str() -> str:
    return datetime.now(TZ_UTC8).strftime("%Y-%m-%d %H:%M:%S")


class EvaWriter:
    """mv.db 統一寫入器，內建正規化、鎖定保護、FTS5 同步與完整歷程留存。"""

    def __init__(
        self,
        db_path: str | Path | None = None,
        *,
        conn: sqlite3.Connection | None = None,
        busy_timeout_ms: int = 10000,
        auto_fts: bool = True,
    ) -> None:
        self._owns_conn = conn is None
        if conn is not None:
            self.conn = conn
        else:
            if db_path is None:
                raise ValueError("必須指定 db_path 或 conn")
            self.conn = connect_db(db_path, busy_timeout_ms=busy_timeout_ms)
        self.auto_fts = auto_fts
        self.resolver = PathResolver.from_db(self.conn)

    def reload_roots(self) -> None:
        self.resolver = PathResolver.from_db(self.conn)

    def __enter__(self) -> EvaWriter:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if exc_type is None:
            self.conn.commit()
        else:
            self.conn.rollback()
        if self._owns_conn:
            self.conn.close()

    def close(self) -> None:
        if self._owns_conn:
            self.conn.close()

    # ------------------------------------------------------------------
    # 作品查詢 / 建立 / 更新
    # ------------------------------------------------------------------
    def resolve_video_id_by_code(self, raw_code: str) -> int | None:
        canon = normalize_code(raw_code)
        if not canon:
            return None
        row = self.conn.execute(
            "SELECT video_id FROM videos WHERE canonical_code = ? AND merged_into_video_id IS NULL",
            (canon,),
        ).fetchone()
        if row:
            return int(row["video_id"])
        row = self.conn.execute(
            """
            SELECT v.video_id
            FROM video_code_aliases a
            JOIN videos v ON v.video_id = a.video_id
            WHERE (a.alias_code = ? COLLATE NOCASE OR a.alias_code = ? COLLATE NOCASE)
              AND v.merged_into_video_id IS NULL
            LIMIT 1
            """,
            ((raw_code or "").strip(), canon),
        ).fetchone()
        return int(row["video_id"]) if row else None

    def add_code_alias(
        self,
        video_id: int,
        alias_code: str,
        *,
        alias_type: str = "raw_code",
        source: str | None = None,
    ) -> None:
        clean = (alias_code or "").strip()
        if not clean:
            return
        norm_key = compact_alias_key(clean)
        if not norm_key:
            return
        self.conn.execute(
            """
            INSERT OR IGNORE INTO video_code_aliases (
                video_id, alias_code, normalized_alias, alias_type, source
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (video_id, clean, norm_key, alias_type, source),
        )

    def find_or_create_coded_video(
        self,
        canonical_code: str,
        *,
        raw_code: str | None = None,
        title: str | None = None,
        original_title: str | None = None,
        release_date: str | None = None,
        director: str | None = None,
        maker: str | None = None,
        series: str | None = None,
        notes: str | None = None,
        metadata_source: str | None = None,
        lock_metadata: bool = False,
        overwrite_non_empty: bool = False,
        ts: str | None = None,
    ) -> tuple[int, bool]:
        canon = normalize_code(canonical_code)
        if not canon:
            raise ValueError(f"無效的番號：{canonical_code!r}")
        now = ts or now_utc8_str()

        row = self.conn.execute(
            """
            SELECT video_id, title, original_title, release_date, director, maker,
                   series, notes, metadata_source, is_metadata_locked, updated_at
            FROM videos
            WHERE canonical_code = ? AND merged_into_video_id IS NULL
            """,
            (canon,),
        ).fetchone()

        if row is None:
            cur = self.conn.execute(
                """
                INSERT INTO videos (
                    code_status, canonical_code, title, original_title,
                    release_date, director, maker, series, notes,
                    metadata_source, is_metadata_locked, created_at, updated_at
                ) VALUES ('coded', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    canon,
                    (title or "").strip(),
                    (original_title or "").strip() or None,
                    (release_date or "").strip() or None,
                    (director or "").strip() or None,
                    (maker or "").strip() or None,
                    (series or "").strip() or None,
                    (notes or "").strip() or None,
                    metadata_source,
                    1 if lock_metadata else 0,
                    now,
                    now,
                ),
            )
            video_id = int(cur.lastrowid)
            self.add_code_alias(video_id, canon, alias_type="canonical", source=metadata_source)
            if raw_code and raw_code.strip().upper() != canon:
                self.add_code_alias(video_id, raw_code.strip(), alias_type="raw_code", source=metadata_source)
            if self.auto_fts:
                sync_video_fts(self.conn, video_id)
            return video_id, True

        video_id = int(row["video_id"])
        is_locked = bool(row["is_metadata_locked"])
        if not is_locked or lock_metadata:
            updates: dict[str, Any] = {}

            def _maybe(col: str, val: str | None) -> None:
                v = (val or "").strip()
                if not v:
                    return
                cur_val = (row[col] or "").strip() if row[col] is not None else ""
                if not cur_val or overwrite_non_empty or lock_metadata:
                    if v != cur_val:
                        updates[col] = v

            _maybe("title", title)
            _maybe("original_title", original_title)
            _maybe("release_date", release_date)
            _maybe("director", director)
            _maybe("maker", maker)
            _maybe("series", series)
            _maybe("notes", notes)

            if lock_metadata and not is_locked:
                updates["is_metadata_locked"] = 1
            if updates:
                if metadata_source:
                    updates["metadata_source"] = metadata_source
                updates["updated_at"] = max(str(row["updated_at"] or ""), now)
                set_clause = ", ".join(f"{k} = ?" for k in updates)
                self.conn.execute(
                    f"UPDATE videos SET {set_clause} WHERE video_id = ?",
                    (*updates.values(), video_id),
                )

        if raw_code and raw_code.strip().upper() != canon:
            self.add_code_alias(video_id, raw_code.strip(), alias_type="raw_code", source=metadata_source)
        if self.auto_fts:
            sync_video_fts(self.conn, video_id)
        return video_id, False

    def create_uncoded_video(
        self,
        *,
        code_status: str = "unidentified",
        title: str = "",
        notes: str | None = None,
        metadata_source: str = "nas_scanner",
    ) -> int:
        if code_status not in ("unidentified", "uncoded"):
            raise ValueError("code_status 必須為 'unidentified' 或 'uncoded'")
        now = now_utc8_str()
        cur = self.conn.execute(
            """
            INSERT INTO videos (
                code_status, canonical_code, title, notes, metadata_source, created_at, updated_at
            ) VALUES (?, NULL, ?, ?, ?, ?, ?)
            """,
            (code_status, title.strip(), notes, metadata_source, now, now),
        )
        vid = int(cur.lastrowid)
        if self.auto_fts:
            sync_video_fts(self.conn, vid)
        return vid

    # ------------------------------------------------------------------
    # 演員 / 來源 / 磁力
    # ------------------------------------------------------------------
    def upsert_actors(self, video_id: int, actor_names: Iterable[str]) -> list[int]:
        ids: list[int] = []
        for raw_name in actor_names:
            name = (raw_name or "").strip()
            if not name or name == "-":
                continue
            alias_row = self.conn.execute(
                "SELECT actor_id FROM actor_aliases WHERE alias_name = ? COLLATE NOCASE",
                (name,),
            ).fetchone()
            if alias_row:
                aid = int(alias_row["actor_id"])
            else:
                self.conn.execute("INSERT OR IGNORE INTO actors (canonical_name) VALUES (?)", (name,))
                aid = int(
                    self.conn.execute(
                        "SELECT actor_id FROM actors WHERE canonical_name = ?", (name,)
                    ).fetchone()["actor_id"]
                )
            self.conn.execute(
                "INSERT OR IGNORE INTO video_actors (video_id, actor_id) VALUES (?, ?)",
                (video_id, aid),
            )
            ids.append(aid)
        if self.auto_fts and ids:
            sync_video_fts(self.conn, video_id)
        return ids

    def upsert_video_source(
        self,
        video_id: int,
        source: str,
        *,
        source_key: str | None = None,
        source_url: str | None = None,
        rating: float | None = None,
        votes: int | None = None,
        title: str | None = None,
        release_date: str | None = None,
        cover_url: str | None = None,
        query_note: str | None = None,
        raw_json: str | None = None,
        ts: str | None = None,
    ) -> None:
        now = ts or now_utc8_str()
        self.conn.execute(
            """
            INSERT INTO video_sources (
                video_id, source, source_key, source_url, rating, votes,
                title, release_date, cover_url, query_note, raw_json,
                first_seen_at, last_seen_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(video_id, source) DO UPDATE SET
                source_key = COALESCE(excluded.source_key, video_sources.source_key),
                source_url = COALESCE(excluded.source_url, video_sources.source_url),
                rating = COALESCE(excluded.rating, video_sources.rating),
                votes = COALESCE(excluded.votes, video_sources.votes),
                title = COALESCE(excluded.title, video_sources.title),
                release_date = COALESCE(excluded.release_date, video_sources.release_date),
                cover_url = COALESCE(excluded.cover_url, video_sources.cover_url),
                query_note = COALESCE(excluded.query_note, video_sources.query_note),
                raw_json = COALESCE(excluded.raw_json, video_sources.raw_json),
                first_seen_at = MIN(video_sources.first_seen_at, excluded.first_seen_at),
                last_seen_at = MAX(video_sources.last_seen_at, excluded.last_seen_at)
            """,
            (
                video_id, source, source_key, source_url, rating, votes,
                title, release_date, cover_url, query_note, raw_json, now, now,
            ),
        )

    def upsert_magnets(
        self,
        video_id: int,
        source: str,
        magnets: Iterable[dict[str, Any]],
        *,
        ts: str | None = None,
        recompute_best: bool = True,
    ) -> int:
        now = ts or now_utc8_str()
        count = 0
        for m in magnets:
            ih = str(m.get("info_hash") or "").strip().lower()
            uri = str(m.get("magnet_uri") or "").strip()
            if not ih or not uri:
                continue
            dn = str(m.get("dn") or "").strip() or extract_dn(uri)
            size_text = str(m.get("size_text") or "-").strip() or "-"
            size_bytes = int(m.get("size_bytes") or 0)
            is_4k = int(bool(m.get("is_4k", 0)))
            is_ltx = int(bool(m.get("is_ltx", 0)))
            has_ch_sub = int(bool(m.get("has_ch_sub", 0)) or (dn != "" and detect_chinese_sub(dn)))
            is_unc = int(
                bool(m.get("is_uncensored", 0))
                or is_ltx == 1
                or (dn != "" and detect_uncensored(dn, is_ltx=(is_ltx == 1)))
            )

            self.conn.execute(
                """
                INSERT INTO magnets (
                    info_hash, video_id, magnet_uri, dn, size_text, size_bytes,
                    is_4k, is_ltx, has_ch_sub, is_uncensored, is_best_choice,
                    first_seen_at, last_seen_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                ON CONFLICT(info_hash) DO UPDATE SET
                    dn = CASE WHEN excluded.dn != '' THEN excluded.dn ELSE magnets.dn END,
                    size_text = CASE
                        WHEN excluded.size_bytes > 0 AND excluded.size_bytes >= magnets.size_bytes
                        THEN excluded.size_text ELSE magnets.size_text END,
                    size_bytes = MAX(magnets.size_bytes, excluded.size_bytes),
                    is_4k = MAX(magnets.is_4k, excluded.is_4k),
                    is_ltx = MAX(magnets.is_ltx, excluded.is_ltx),
                    has_ch_sub = MAX(magnets.has_ch_sub, excluded.has_ch_sub),
                    is_uncensored = MAX(magnets.is_uncensored, excluded.is_uncensored),
                    first_seen_at = MIN(magnets.first_seen_at, excluded.first_seen_at),
                    last_seen_at = MAX(magnets.last_seen_at, excluded.last_seen_at)
                """,
                (
                    ih, video_id, uri, dn, size_text, size_bytes,
                    is_4k, is_ltx, has_ch_sub, is_unc, now, now,
                ),
            )
            self.conn.execute(
                """
                INSERT INTO magnet_sources (info_hash, source, source_url, first_seen_at, last_seen_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(info_hash, source) DO UPDATE SET
                    source_url = COALESCE(excluded.source_url, magnet_sources.source_url),
                    first_seen_at = MIN(magnet_sources.first_seen_at, excluded.first_seen_at),
                    last_seen_at = MAX(magnet_sources.last_seen_at, excluded.last_seen_at)
                """,
                (ih, source, m.get("source_url"), now, now),
            )
            count += 1

        if recompute_best and count > 0:
            self.recompute_best_magnet(video_id)
        return count

    def recompute_best_magnet(self, video_id: int) -> str | None:
        """依 _LTX > 4K > size_bytes > _C(中字) > last_seen_at 選定唯一最佳磁力。"""
        self.conn.execute("UPDATE magnets SET is_best_choice = 0 WHERE video_id = ?", (video_id,))
        best = self.conn.execute(
            """
            SELECT info_hash FROM magnets
            WHERE video_id = ?
            ORDER BY is_ltx DESC, is_4k DESC, size_bytes DESC, has_ch_sub DESC,
                     last_seen_at DESC, info_hash ASC
            LIMIT 1
            """,
            (video_id,),
        ).fetchone()
        if not best:
            return None
        ih = str(best["info_hash"])
        self.conn.execute("UPDATE magnets SET is_best_choice = 1 WHERE info_hash = ?", (ih,))
        return ih

    def recompute_all_magnet_flags(self) -> dict[str, int]:
        """全表冪等重算 has_ch_sub、is_uncensored 與 is_best_choice。"""
        rows = self.conn.execute(
            "SELECT info_hash, magnet_uri, dn, is_ltx, has_ch_sub, is_uncensored FROM magnets"
        ).fetchall()
        updates = []
        for r in rows:
            dn = r["dn"] or extract_dn(r["magnet_uri"])
            has_ltx = r["is_ltx"] == 1
            has_sub = 1 if (r["has_ch_sub"] == 1 or (dn != "" and detect_chinese_sub(dn))) else 0
            has_unc = 1 if (
                r["is_uncensored"] == 1 or has_ltx or (dn != "" and detect_uncensored(dn, is_ltx=has_ltx))
            ) else 0
            updates.append((has_sub, has_unc, dn, r["info_hash"]))
        self.conn.executemany(
            "UPDATE magnets SET has_ch_sub = ?, is_uncensored = ?, dn = ? WHERE info_hash = ?",
            updates,
        )
        self.conn.execute("UPDATE magnets SET is_best_choice = 0")
        self.conn.execute(
            """
            WITH ranked AS (
                SELECT
                    info_hash,
                    ROW_NUMBER() OVER (
                        PARTITION BY video_id
                        ORDER BY is_ltx DESC, is_4k DESC, size_bytes DESC,
                                 has_ch_sub DESC, last_seen_at DESC, info_hash ASC
                    ) AS rn
                FROM magnets
            )
            UPDATE magnets SET is_best_choice = 1
            WHERE info_hash IN (SELECT info_hash FROM ranked WHERE rn = 1)
            """
        )
        return {
            "magnets": len(rows),
            "best_yes": int(self.conn.execute("SELECT COUNT(*) FROM magnets WHERE is_best_choice = 1").fetchone()[0]),
            "sub_yes": int(self.conn.execute("SELECT COUNT(*) FROM magnets WHERE has_ch_sub = 1").fetchone()[0]),
            "ltx_yes": int(self.conn.execute("SELECT COUNT(*) FROM magnets WHERE is_ltx = 1").fetchone()[0]),
            "unc_yes": int(self.conn.execute("SELECT COUNT(*) FROM magnets WHERE is_uncensored = 1").fetchone()[0]),
            "k4_yes": int(self.conn.execute("SELECT COUNT(*) FROM magnets WHERE is_4k = 1").fetchone()[0]),
        }

    def upsert_crawled_video(
        self,
        *,
        raw_code: str,
        source: str,
        title: str | None = None,
        original_title: str | None = None,
        release_date: str | None = None,
        actors: Iterable[str] = (),
        director: str | None = None,
        maker: str | None = None,
        series: str | None = None,
        rating: float | None = None,
        votes: int | None = None,
        query_note: str | None = None,
        cover_url: str | None = None,
        source_url: str | None = None,
        source_key: str | None = None,
        raw_json: str | None = None,
        magnets: Iterable[dict[str, Any]] = (),
        ts: str | None = None,
    ) -> int:
        """單一交易寫入爬蟲取得的作品、演員、來源評分、封面網址與磁力連結。"""
        now = ts or now_utc8_str()
        existing_vid = self.resolve_video_id_by_code(raw_code)
        if existing_vid is not None:
            canon_row = self.conn.execute(
                "SELECT canonical_code FROM videos WHERE video_id = ?", (existing_vid,)
            ).fetchone()
            target_code = str(canon_row["canonical_code"] or raw_code)
        else:
            target_code = raw_code

        video_id, _ = self.find_or_create_coded_video(
            target_code,
            raw_code=raw_code,
            title=title,
            original_title=original_title,
            release_date=release_date,
            director=director,
            maker=maker,
            series=series,
            metadata_source=source,
            ts=now,
        )
        if actors:
            self.upsert_actors(video_id, actors)
        self.upsert_video_source(
            video_id,
            source,
            source_key=source_key,
            source_url=source_url,
            rating=rating,
            votes=votes,
            title=title,
            release_date=release_date,
            cover_url=cover_url,
            query_note=query_note,
            raw_json=raw_json,
            ts=now,
        )
        if magnets:
            self.upsert_magnets(video_id, source, magnets, ts=now, recompute_best=True)
        return video_id

    # ------------------------------------------------------------------
    # 實體檔案與永久位置留存（只增不刪）
    # ------------------------------------------------------------------
    def ensure_physical_location(
        self,
        *,
        video_id: int,
        file_id: int | None,
        location_type: str,
        asset_type: str | None,
        storage_root_id: int,
        relative_path: str,
        location_state: str,
        evidence_source: str,
        size_bytes: int | None = None,
        mtime_ns: int | None = None,
        sha256: str | None = None,
        quick_hash: str | None = None,
        ts: str | None = None,
        note: str | None = None,
    ) -> int:
        now = ts or now_utc8_str()
        mtime_ns = to_sqlite_i64(mtime_ns)
        rel = normalize_relpath(relative_path)
        rendered = self.resolver.render_paths(storage_root_id, rel)
        departed_at = now if location_state in ("moved_out", "deleted", "missing", "historical_only") else None

        existing = self.conn.execute(
            """
            SELECT location_id FROM physical_locations
            WHERE video_id = ? AND location_type = ? AND storage_root_id = ? AND relative_path = ?
            """,
            (video_id, location_type, storage_root_id, rel),
        ).fetchone()
        if existing:
            loc_id = int(existing["location_id"])
            self.conn.execute(
                """
                UPDATE physical_locations SET
                    file_id = COALESCE(?, file_id),
                    asset_type = COALESCE(?, asset_type),
                    raw_linux_path = COALESCE(?, raw_linux_path),
                    raw_smb_path = COALESCE(?, raw_smb_path),
                    location_state = ?,
                    size_bytes = COALESCE(?, size_bytes),
                    mtime_ns = COALESCE(?, mtime_ns),
                    sha256 = COALESCE(?, sha256),
                    quick_hash = COALESCE(?, quick_hash),
                    last_seen_at = ?,
                    departed_at = CASE WHEN ? = 'active' THEN NULL ELSE COALESCE(departed_at, ?) END,
                    note = COALESCE(?, note)
                WHERE location_id = ?
                """,
                (
                    file_id, asset_type, rendered["linux"], rendered["smb_unc"],
                    location_state, size_bytes, mtime_ns, sha256, quick_hash,
                    now, location_state, departed_at, note, loc_id,
                ),
            )
        else:
            cur = self.conn.execute(
                """
                INSERT INTO physical_locations (
                    video_id, file_id, location_type, asset_type,
                    storage_root_id, relative_path, raw_linux_path, raw_smb_path,
                    location_state, size_bytes, mtime_ns, sha256, quick_hash,
                    evidence_source, first_seen_at, last_seen_at, departed_at, note
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    video_id, file_id, location_type, asset_type,
                    storage_root_id, rel, rendered["linux"], rendered["smb_unc"],
                    location_state, size_bytes, mtime_ns, sha256, quick_hash,
                    evidence_source, now, now, departed_at, note,
                ),
            )
            loc_id = int(cur.lastrowid)

        if self.auto_fts:
            sync_location_fts(self.conn, loc_id)
        return loc_id

    def add_location_transition(
        self,
        *,
        video_id: int,
        file_id: int | None,
        from_location_id: int | None,
        to_location_id: int | None,
        granularity: str,
        action: str,
        batch_id: str | None = None,
        sha256: str | None = None,
        quick_hash: str | None = None,
        occurred_at: str | None = None,
        note: str | None = None,
    ) -> int:
        ts = occurred_at or now_utc8_str()
        cur = self.conn.execute(
            """
            INSERT INTO location_transitions (
                video_id, file_id, from_location_id, to_location_id,
                granularity, action, batch_id, sha256, quick_hash, occurred_at, note
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                video_id, file_id, from_location_id, to_location_id,
                granularity, action, batch_id, sha256, quick_hash, ts, note,
            ),
        )
        return int(cur.lastrowid)

    def upsert_media_file_and_location(
        self,
        *,
        video_id: int,
        storage_root_id: int,
        relative_path: str,
        size_bytes: int | None = None,
        mtime_ns: int | None = None,
        inode: int | None = None,
        dev_id: int | None = None,
        sha256: str | None = None,
        quick_hash: str | None = None,
        asset_type: str | None = None,
        is_primary: int = 0,
        force_ch_sub: bool = False,
        evidence_source: str = "nas_scanner",
        origin_tag: str | None = None,
        run_id: int | None = None,
        ts: str | None = None,
    ) -> tuple[int, int]:
        """建立或更新 media_files 並同步寫入 active 的 physical_locations，回傳 (file_id, location_id)。"""
        now = ts or now_utc8_str()
        mtime_ns = to_sqlite_i64(mtime_ns)
        inode = to_sqlite_i64(inode)
        dev_id = to_sqlite_i64(dev_id)
        rel = normalize_relpath(relative_path)
        p = PurePosixPath(rel)
        filename = p.name
        ext = p.suffix.lower()
        sig = parse_filename_signals(rel, force_ch_sub=force_ch_sub)
        final_asset_type = asset_type or sig.asset_type

        existing = self.conn.execute(
            "SELECT file_id FROM media_files WHERE storage_root_id = ? AND relative_path = ?",
            (storage_root_id, rel),
        ).fetchone()
        if existing:
            file_id = int(existing["file_id"])
            self.conn.execute(
                """
                UPDATE media_files SET
                    video_id = ?, asset_type = ?, filename = ?, ext = ?,
                    size_bytes = COALESCE(?, size_bytes),
                    mtime_ns = COALESCE(?, mtime_ns),
                    inode = COALESCE(?, inode),
                    dev_id = COALESCE(?, dev_id),
                    sha256 = COALESCE(?, sha256),
                    quick_hash = COALESCE(?, quick_hash),
                    is_primary = CASE WHEN ? = 1 THEN 1 ELSE is_primary END,
                    is_4k = ?, is_ch_sub = ?, is_uncensored = ?, is_ltx = ?,
                    part_label = COALESCE(?, part_label),
                    status = 'present', last_seen_at = ?, seen_run_id = COALESCE(?, seen_run_id)
                WHERE file_id = ?
                """,
                (
                    video_id, final_asset_type, filename, ext,
                    size_bytes, mtime_ns, inode, dev_id, sha256, quick_hash,
                    is_primary, sig.is_4k, sig.is_ch_sub, sig.is_uncensored, sig.is_ltx,
                    sig.part_label, now, run_id, file_id,
                ),
            )
        else:
            cur = self.conn.execute(
                """
                INSERT INTO media_files (
                    video_id, asset_type, storage_root_id, relative_path, filename, ext,
                    size_bytes, mtime_ns, inode, dev_id, sha256, quick_hash,
                    is_primary, is_4k, is_ch_sub, is_uncensored, is_ltx, part_label,
                    origin_tag, status, first_seen_at, last_seen_at, seen_run_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'present', ?, ?, ?)
                """,
                (
                    video_id, final_asset_type, storage_root_id, rel, filename, ext,
                    size_bytes, mtime_ns, inode, dev_id, sha256, quick_hash,
                    is_primary, sig.is_4k, sig.is_ch_sub, sig.is_uncensored, sig.is_ltx,
                    sig.part_label, origin_tag, now, now, run_id,
                ),
            )
            file_id = int(cur.lastrowid)

        loc_id = self.ensure_physical_location(
            video_id=video_id,
            file_id=file_id,
            location_type="file",
            asset_type=final_asset_type,
            storage_root_id=storage_root_id,
            relative_path=rel,
            location_state="active",
            evidence_source=evidence_source,
            size_bytes=size_bytes,
            mtime_ns=mtime_ns,
            sha256=sha256,
            quick_hash=quick_hash,
            ts=now,
        )
        self.conn.execute(
            "UPDATE media_files SET current_location_id = ? WHERE file_id = ?",
            (loc_id, file_id),
        )
        return file_id, loc_id

    def record_file_move(
        self,
        *,
        file_id: int,
        new_root_id: int,
        new_rel_path: str,
        action: str = "detected_move",
        size_bytes: int | None = None,
        mtime_ns: int | None = None,
        inode: int | None = None,
        dev_id: int | None = None,
        sha256: str | None = None,
        quick_hash: str | None = None,
        batch_id: str | None = None,
        evidence_source: str = "nas_scanner",
        note: str | None = None,
        run_id: int | None = None,
        ts: str | None = None,
    ) -> int:
        """將既有 media_file 搬移至新位置：舊 location 改 moved_out、新 location 設 active、追加 transition。"""
        now = ts or now_utc8_str()
        mtime_ns = to_sqlite_i64(mtime_ns)
        inode = to_sqlite_i64(inode)
        dev_id = to_sqlite_i64(dev_id)
        row = self.conn.execute(
            "SELECT * FROM media_files WHERE file_id = ?", (file_id,)
        ).fetchone()
        if not row:
            raise ValueError(f"找不到 file_id={file_id}")
        video_id = int(row["video_id"])
        old_loc_id = row["current_location_id"]
        old_root_id = int(row["storage_root_id"])
        old_rel = str(row["relative_path"])

        if old_loc_id is None:
            old_loc_id = self.ensure_physical_location(
                video_id=video_id,
                file_id=file_id,
                location_type="file",
                asset_type=row["asset_type"],
                storage_root_id=old_root_id,
                relative_path=old_rel,
                location_state="moved_out",
                evidence_source=evidence_source,
                ts=now,
            )
        else:
            self.conn.execute(
                """
                UPDATE physical_locations
                SET location_state = 'moved_out', departed_at = COALESCE(departed_at, ?), last_seen_at = ?
                WHERE location_id = ?
                """,
                (now, now, int(old_loc_id)),
            )

        new_rel = normalize_relpath(new_rel_path)
        new_loc_id = self.ensure_physical_location(
            video_id=video_id,
            file_id=file_id,
            location_type="file",
            asset_type=row["asset_type"],
            storage_root_id=new_root_id,
            relative_path=new_rel,
            location_state="active",
            evidence_source=evidence_source,
            size_bytes=size_bytes if size_bytes is not None else row["size_bytes"],
            mtime_ns=mtime_ns if mtime_ns is not None else row["mtime_ns"],
            sha256=sha256 or row["sha256"],
            quick_hash=quick_hash or row["quick_hash"],
            ts=now,
            note=note,
        )

        # 補建新父資料夾位置
        parent_rel = str(PurePosixPath(new_rel).parent)
        if parent_rel and parent_rel != ".":
            self.ensure_physical_location(
                video_id=video_id,
                file_id=None,
                location_type="folder",
                asset_type=None,
                storage_root_id=new_root_id,
                relative_path=parent_rel,
                location_state="active",
                evidence_source=evidence_source,
                ts=now,
            )

        p = PurePosixPath(new_rel)
        sig = parse_filename_signals(new_rel)
        self.conn.execute(
            """
            UPDATE media_files SET
                storage_root_id = ?, relative_path = ?, filename = ?, ext = ?,
                current_location_id = ?,
                size_bytes = COALESCE(?, size_bytes),
                mtime_ns = COALESCE(?, mtime_ns),
                inode = COALESCE(?, inode),
                dev_id = COALESCE(?, dev_id),
                sha256 = COALESCE(?, sha256),
                quick_hash = COALESCE(?, quick_hash),
                is_4k = ?, is_ch_sub = ?, is_uncensored = ?, is_ltx = ?,
                part_label = COALESCE(?, part_label),
                status = 'present', last_seen_at = ?, seen_run_id = COALESCE(?, seen_run_id)
            WHERE file_id = ?
            """,
            (
                new_root_id, new_rel, p.name, p.suffix.lower(), new_loc_id,
                size_bytes, mtime_ns, inode, dev_id, sha256, quick_hash,
                sig.is_4k, sig.is_ch_sub, sig.is_uncensored, sig.is_ltx, sig.part_label,
                now, run_id, file_id,
            ),
        )

        self.add_location_transition(
            video_id=video_id,
            file_id=file_id,
            from_location_id=int(old_loc_id),
            to_location_id=new_loc_id,
            granularity="file",
            action=action,
            batch_id=batch_id,
            sha256=sha256 or row["sha256"],
            quick_hash=quick_hash or row["quick_hash"],
            occurred_at=now,
            note=note,
        )
        return new_loc_id

    def record_file_deleted(
        self,
        *,
        file_id: int,
        state: str = "deleted",
        action: str = "delete",
        batch_id: str | None = None,
        sha256: str | None = None,
        note: str | None = None,
        ts: str | None = None,
    ) -> None:
        """標記檔案為 deleted 或 missing（永不硬刪除 physical_locations）。"""
        now = ts or now_utc8_str()
        row = self.conn.execute(
            "SELECT video_id, current_location_id, storage_root_id, relative_path, asset_type, sha256 FROM media_files WHERE file_id = ?",
            (file_id,),
        ).fetchone()
        if not row:
            return
        self.conn.execute(
            "UPDATE media_files SET status = ?, last_seen_at = ? WHERE file_id = ?",
            (state, now, file_id),
        )
        loc_id = row["current_location_id"]
        if loc_id is not None:
            self.conn.execute(
                """
                UPDATE physical_locations
                SET location_state = ?, departed_at = COALESCE(departed_at, ?), last_seen_at = ?,
                    sha256 = COALESCE(?, sha256), note = COALESCE(?, note)
                WHERE location_id = ?
                """,
                (state, now, now, sha256, note, int(loc_id)),
            )
            if state == "deleted":
                self.add_location_transition(
                    video_id=int(row["video_id"]),
                    file_id=file_id,
                    from_location_id=int(loc_id),
                    to_location_id=None,
                    granularity="file",
                    action=action,
                    batch_id=batch_id,
                    sha256=sha256 or row["sha256"],
                    occurred_at=now,
                    note=note,
                )

    def record_folder_deleted(
        self,
        *,
        video_id: int,
        storage_root_id: int,
        relative_path: str,
        batch_id: str | None = None,
        note: str | None = None,
        ts: str | None = None,
    ) -> None:
        now = ts or now_utc8_str()
        rel = normalize_relpath(relative_path)
        row = self.conn.execute(
            """
            SELECT location_id FROM physical_locations
            WHERE video_id = ? AND location_type = 'folder' AND storage_root_id = ? AND relative_path = ?
            """,
            (video_id, storage_root_id, rel),
        ).fetchone()
        if not row:
            return
        loc_id = int(row["location_id"])
        self.conn.execute(
            """
            UPDATE physical_locations
            SET location_state = 'deleted', departed_at = COALESCE(departed_at, ?), last_seen_at = ?,
                note = COALESCE(?, note)
            WHERE location_id = ?
            """,
            (now, now, note, loc_id),
        )
        self.add_location_transition(
            video_id=video_id,
            file_id=None,
            from_location_id=loc_id,
            to_location_id=None,
            granularity="folder",
            action="delete",
            batch_id=batch_id,
            occurred_at=now,
            note=note,
        )

    # ------------------------------------------------------------------
    # 稽核紀錄
    # ------------------------------------------------------------------
    def record_ingestion_run(
        self,
        *,
        runner_type: str,
        target: str,
        started_at: str,
        status: str = "completed",
        items_scanned: int = 0,
        items_added: int = 0,
        items_updated: int = 0,
        items_moved: int = 0,
        error_count: int = 0,
        summary: dict[str, Any] | None = None,
    ) -> int:
        cur = self.conn.execute(
            """
            INSERT INTO ingestion_runs (
                runner_type, target, started_at, finished_at, status,
                items_scanned, items_added, items_updated, items_moved, error_count, summary_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                runner_type,
                target,
                started_at,
                now_utc8_str(),
                status,
                items_scanned,
                items_added,
                items_updated,
                items_moved,
                error_count,
                json.dumps(summary or {}, ensure_ascii=False),
            ),
        )
        return int(cur.lastrowid)
