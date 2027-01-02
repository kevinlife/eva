"""詳情頁 Aria2 目錄／散檔「入庫」掃描預覽、背景 FIFO 搬移佇列與 transfer_jobs 永久紀錄服務。

核心規則：
- FC2 開頭番號 → 搬移至 JCD_FC2 扁平目錄（{canonical_code}/）
- 其他番號     → 搬移至 JCD_AVS 三層目錄（{首字}/{前綴}/{canonical_code}/）
- 封面冷熱分離 → 圖片檔歸檔至本機長開 EVA_COVERS（{首字}/{前綴}/{canonical_code}/）並產生 WebP 縮圖
- 跨磁區校驗   → 使用 safe_move_file_with_progress 進行完整 SHA-256 重讀校驗，絕不覆蓋既有檔案
- 雜檔處理     → 僅搬移影片、字幕、.nfo（封面進 EVA_COVERS），其餘 .torrent/.url/.html/.txt 等略過；
                 若啟用 cleanup_source 且全部目標檔搬移成功，刪除來源目錄／空父層（嚴格限於 inbox_dir 以下）
- DB 不變量    → 寫入 media_files、Append-Only physical_locations 與 location_transitions，
                 同步 videos_fts / locations_fts，且絕不覆蓋 videos 主表人工 Metadata
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path, PurePosixPath
import queue
import re
import shutil
import sqlite3
import threading
import time
from typing import Any

from eva.core.db import (
    connect_db,
    ensure_storage_roots,
    ensure_transfer_jobs_table,
    mark_stale_transfer_jobs_interrupted,
    sync_location_fts,
    sync_video_fts,
)
from eva.core.eva_writer import EvaWriter, now_utc8_str
from eva.core.file_ops import compute_quick_hash, safe_move_file_with_progress
from eva.core.logger import EvaLogger
from eva.core.normalizer import (
    choose_non_duplicate_relpath,
    classify_asset_type,
    compact_alias_key,
    compute_coded_target_dir,
    extract_code_from_filename,
    normalize_code,
)
from eva.core.path_resolver import (
    derive_container_mount_prefix,
    is_storage_root_mounted,
    resolve_runtime_root_path,
)
from eva.core.settings import EvaSettings
from eva.services.thumbs import (
    DEFAULT_THUMB_WIDTHS,
    build_thumb_cache_path,
    generate_webp_thumb,
    pillow_available,
)
from eva.sources.common import HttpClient, download_and_validate_cover

INCOMPLETE_EXTS = (".aria2", ".part", ".!qb", ".tmp", ".eva_tmp")
MIN_COVER_BYTES = 5120
_IGNORE_DIR_NAMES = {"@recycle", "#recycle", "@eadir", ".git", ".thumbs"}


def _is_incomplete_name(name: str) -> bool:
    low = name.lower()
    return any(low.endswith(ext) for ext in INCOMPLETE_EXTS)


def _has_incomplete_sibling(file_path: Path) -> list[str]:
    found: list[str] = []
    for ext in (".aria2", ".part", ".!qb"):
        cand = file_path.parent / (file_path.name + ext)
        if cand.exists():
            found.append(cand.name)
    return found


def _safe_rel_to(path: Path, base: Path) -> str | None:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except Exception:
        return None


def _resolve_target_routing(canonical_code: str) -> tuple[str, str, str]:
    """回傳 (target_root_code, target_dir_rel, cover_target_dir_rel)。"""
    canon = canonical_code.strip().upper()
    cover_dir_rel = compute_coded_target_dir(canon)
    if canon.startswith("FC2"):
        return "JCD_FC2", canon, cover_dir_rel
    return "JCD_AVS", compute_coded_target_dir(canon), cover_dir_rel


def _collect_match_keys(conn: sqlite3.Connection, video_id: int, canonical_code: str) -> tuple[set[str], set[str]]:
    """收集比對用標準番號集合與壓縮鍵集合（含 video_code_aliases）。"""
    canon_keys: set[str] = set()
    compact_keys: set[str] = set()

    def add_key(raw: str | None) -> None:
        if not raw:
            return
        n = normalize_code(raw)
        if n:
            canon_keys.add(n.upper())
        c = compact_alias_key(n or raw)
        if c:
            compact_keys.add(c.upper())

    add_key(canonical_code)
    rows = conn.execute(
        "SELECT alias_code FROM video_code_aliases WHERE video_id = ?",
        (video_id,),
    ).fetchall()
    for r in rows:
        add_key(str(r["alias_code"]))
    return canon_keys, compact_keys


def _text_matches_code(
    text: str,
    canon_keys: set[str],
    compact_keys: set[str],
) -> bool:
    """嚴謹比對檔名／目錄名是否符合指定番號集合（避免 DOCM-007 誤中 DOCM-0070）。"""
    if not text:
        return False
    # 先用標準抽取器萃取主番號
    extracted = extract_code_from_filename(text)
    if extracted:
        norm_ext = normalize_code(extracted).upper()
        if norm_ext in canon_keys:
            return True
        if compact_alias_key(norm_ext).upper() in compact_keys:
            return True

    # 再以邊界正規表達式掃描文字內所有候選片段（處理含多餘標籤或無標準分隔之命名）
    upper_text = text.upper()
    for ck in canon_keys:
        if not ck:
            continue
        # 允許 '-' 被空白、底線或省略取代
        parts = [re.escape(p) for p in ck.split("-") if p]
        if not parts:
            continue
        pattern = r"(?<![A-Z0-9])" + r"[-_ ]?".join(parts) + r"(?![0-9])"
        if re.search(pattern, upper_text):
            return True
    return False


def _classify_file_for_intake(file_path: Path) -> str:
    """分類單一檔案：move_nas / move_cover / skip_junk。"""
    if _is_incomplete_name(file_path.name):
        return "skip_junk"
    asset_type = classify_asset_type(file_path.name)
    if asset_type in ("video", "subtitle", "nfo"):
        return "move_nas"
    if asset_type == "cover":
        try:
            size = file_path.stat().st_size
        except OSError:
            return "skip_junk"
        return "move_cover" if size >= MIN_COVER_BYTES else "skip_junk"
    return "skip_junk"


def _file_info_dict(file_path: Path, base_dir: Path, category: str) -> dict[str, Any]:
    try:
        st = file_path.stat()
        size = int(st.st_size)
    except OSError:
        size = 0
    rel = _safe_rel_to(file_path, base_dir) or file_path.name
    return {
        "rel_path": rel,
        "name": file_path.name,
        "size_bytes": size,
        "asset_type": classify_asset_type(file_path.name),
        "category": category,
    }


def _build_directory_candidate(dir_path: Path, inbox_dir: Path) -> dict[str, Any]:
    rel = _safe_rel_to(dir_path, inbox_dir) or dir_path.name
    nas_files: list[dict[str, Any]] = []
    cover_files: list[dict[str, Any]] = []
    junk_files: list[dict[str, Any]] = []
    incomplete_files: list[str] = []

    # 檢查同層是否有 {dirname}.aria2
    aria2_sibling = dir_path.parent / (dir_path.name + ".aria2")
    if aria2_sibling.exists():
        incomplete_files.append(aria2_sibling.name)

    for root, dirs, files in os.walk(dir_path):
        dirs[:] = sorted(d for d in dirs if d.lower() not in _IGNORE_DIR_NAMES)
        root_p = Path(root)
        for fname in sorted(files):
            fp = root_p / fname
            if _is_incomplete_name(fname):
                incomplete_files.append(_safe_rel_to(fp, inbox_dir) or fname)
                continue
            cat = _classify_file_for_intake(fp)
            info = _file_info_dict(fp, inbox_dir, cat)
            if cat == "move_nas":
                nas_files.append(info)
            elif cat == "move_cover":
                cover_files.append(info)
            else:
                junk_files.append(info)

    move_bytes = sum(f["size_bytes"] for f in nas_files) + sum(f["size_bytes"] for f in cover_files)
    move_count = len(nas_files) + len(cover_files)
    return {
        "source_rel_path": rel,
        "kind": "directory",
        "display_name": dir_path.name,
        "has_incomplete": len(incomplete_files) > 0,
        "incomplete_files": sorted(set(incomplete_files)),
        "nas_files": nas_files,
        "cover_files": cover_files,
        "junk_files": junk_files,
        "move_file_count": move_count,
        "move_total_bytes": move_bytes,
    }


def _build_file_candidate(video_file: Path, inbox_dir: Path) -> dict[str, Any]:
    rel = _safe_rel_to(video_file, inbox_dir) or video_file.name
    nas_files = [_file_info_dict(video_file, inbox_dir, "move_nas")]
    cover_files: list[dict[str, Any]] = []
    junk_files: list[dict[str, Any]] = []
    incomplete_files = _has_incomplete_sibling(video_file)

    # 配對同目錄同主幹的字幕／.nfo／封面檔
    stem_low = video_file.stem.lower()
    try:
        siblings = sorted(video_file.parent.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        siblings = []
    for sib in siblings:
        if sib == video_file or not sib.is_file():
            continue
        if _is_incomplete_name(sib.name):
            continue
        sib_stem_low = sib.stem.lower()
        if sib_stem_low == stem_low or sib_stem_low.startswith(stem_low + "."):
            cat = _classify_file_for_intake(sib)
            if cat == "move_nas" and classify_asset_type(sib.name) in ("subtitle", "nfo"):
                nas_files.append(_file_info_dict(sib, inbox_dir, "move_nas"))
                incomplete_files.extend(_has_incomplete_sibling(sib))
            elif cat == "move_cover":
                cover_files.append(_file_info_dict(sib, inbox_dir, "move_cover"))

    move_bytes = sum(f["size_bytes"] for f in nas_files) + sum(f["size_bytes"] for f in cover_files)
    return {
        "source_rel_path": rel,
        "kind": "file",
        "display_name": video_file.name,
        "has_incomplete": len(incomplete_files) > 0,
        "incomplete_files": sorted(set(incomplete_files)),
        "nas_files": nas_files,
        "cover_files": cover_files,
        "junk_files": junk_files,
        "move_file_count": len(nas_files) + len(cover_files),
        "move_total_bytes": move_bytes,
    }


def _resolve_root_runtime_and_mount(
    conn: sqlite3.Connection,
    settings: EvaSettings,
    root_code: str,
) -> tuple[int | None, Path, bool, str | None]:
    """回傳 (root_id, runtime_path, mounted, db_nas_linux_path)。"""
    row = conn.execute(
        """
        SELECT r.root_id, r.nas_linux_path,
               (SELECT COUNT(*) FROM media_files m WHERE m.storage_root_id = r.root_id AND m.status = 'present') AS present_files
        FROM storage_roots r
        WHERE UPPER(r.root_code) = ?
        """,
        (root_code.upper(),),
    ).fetchone()
    jcd_row = conn.execute(
        "SELECT nas_linux_path FROM storage_roots WHERE UPPER(root_code) = 'JCD_AVS'"
    ).fetchone()
    pmap = derive_container_mount_prefix(
        str(jcd_row["nas_linux_path"]) if jcd_row and jcd_row["nas_linux_path"] else None,
        settings.avs_root,
    )
    db_path = str(row["nas_linux_path"]) if row and row["nas_linux_path"] else ""
    runtime_path = resolve_runtime_root_path(
        root_code,
        db_path,
        avs_root=settings.avs_root,
        cover_dir=settings.cover_dir,
        extra_roots=getattr(settings, "extra_roots", ()),
        mount_prefix_map=pmap,
    )
    expected_files = int(row["present_files"] or 0) if row else 0
    mounted = is_storage_root_mounted(runtime_path, expected_files=expected_files)
    root_id = int(row["root_id"]) if row else None
    return root_id, runtime_path, mounted, (db_path or None)


def preview_video_intake(
    conn: sqlite3.Connection,
    settings: EvaSettings,
    video_id: int,
) -> dict[str, Any]:
    """掃描 EVA_INBOX_DIR（含子目錄）找出符合指定作品番號的目錄與散檔，產生入庫預覽計畫。"""
    vrow = conn.execute(
        "SELECT video_id, canonical_code, code_status, title FROM videos WHERE video_id = ? AND merged_into_video_id IS NULL",
        (video_id,),
    ).fetchone()
    if vrow is None:
        raise LookupError(f"找不到指定的作品（video_id={video_id}）")
    if str(vrow["code_status"]) != "coded" or not vrow["canonical_code"]:
        raise ValueError("僅有標準番號的作品支援入庫，請先執行「轉正番號」")

    canonical_code = str(vrow["canonical_code"]).strip().upper()
    target_root_code, target_dir_rel, cover_target_dir_rel = _resolve_target_routing(canonical_code)
    _, _, target_mounted, target_db_path = _resolve_root_runtime_and_mount(conn, settings, target_root_code)

    existing_cover_row = conn.execute(
        """
        SELECT COUNT(*) FROM media_files
        WHERE video_id = ? AND asset_type IN ('cover', 'fanart') AND status = 'present'
        """,
        (video_id,),
    ).fetchone()
    has_existing_cover = int(existing_cover_row[0] or 0) > 0 if existing_cover_row else False

    web_cov_row = conn.execute(
        """
        SELECT cover_url FROM video_sources
        WHERE video_id = ? AND cover_url IS NOT NULL AND TRIM(cover_url) != ''
        ORDER BY last_seen_at DESC, source ASC
        LIMIT 1
        """,
        (video_id,),
    ).fetchone()
    web_cover_url = str(web_cov_row["cover_url"]).strip() if web_cov_row else None

    inbox_dir = settings.inbox_dir
    inbox_exists = False
    inbox_error: str | None = None
    candidates: list[dict[str, Any]] = []

    try:
        inbox_exists = inbox_dir.is_dir()
        if inbox_exists:
            canon_keys, compact_keys = _collect_match_keys(conn, video_id, canonical_code)
            seen_rel: set[str] = set()
            for root, dirs, files in os.walk(inbox_dir):
                root_p = Path(root)
                kept_dirs: list[str] = []
                for dname in sorted(dirs):
                    if dname.lower() in _IGNORE_DIR_NAMES:
                        continue
                    dp = root_p / dname
                    if _text_matches_code(dname, canon_keys, compact_keys):
                        cand = _build_directory_candidate(dp, inbox_dir)
                        if cand["source_rel_path"] not in seen_rel:
                            seen_rel.add(cand["source_rel_path"])
                            candidates.append(cand)
                        # 目錄已命中則剪枝，不重複拆解其子目錄／檔案
                        continue
                    kept_dirs.append(dname)
                dirs[:] = kept_dirs

                for fname in sorted(files):
                    if _is_incomplete_name(fname):
                        continue
                    if classify_asset_type(fname) != "video":
                        continue
                    fp = root_p / fname
                    if _text_matches_code(fname, canon_keys, compact_keys):
                        cand = _build_file_candidate(fp, inbox_dir)
                        if cand["source_rel_path"] not in seen_rel:
                            seen_rel.add(cand["source_rel_path"])
                            candidates.append(cand)
    except OSError as exc:
        inbox_error = f"無法存取下載目錄：{exc}"

    return {
        "video_id": int(vrow["video_id"]),
        "canonical_code": canonical_code,
        "title": str(vrow["title"] or canonical_code),
        "inbox_dir": str(inbox_dir),
        "inbox_exists": inbox_exists,
        "inbox_error": inbox_error,
        "target_root_code": target_root_code,
        "target_dir_rel": target_dir_rel,
        "target_db_path": target_db_path,
        "target_mounted": target_mounted,
        "cover_target_dir_rel": cover_target_dir_rel,
        "has_existing_cover": has_existing_cover,
        "web_cover_url": web_cover_url,
        "candidates": candidates,
    }


def _row_to_job_dict(row: sqlite3.Row) -> dict[str, Any]:
    try:
        source_paths = json.loads(row["source_paths_json"] or "[]")
    except Exception:
        source_paths = []
    try:
        files_detail = json.loads(row["files_detail_json"] or "[]")
    except Exception:
        files_detail = []
    total_bytes = int(row["total_bytes"] or 0)
    transferred = int(row["transferred_bytes"] or 0)
    pct = 100.0 if row["status"] == "completed" else (
        round(min(100.0, (transferred * 100.0) / total_bytes), 1) if total_bytes > 0 else 0.0
    )
    return {
        "job_id": int(row["job_id"]),
        "job_type": str(row["job_type"]),
        "video_id": int(row["video_id"]) if row["video_id"] is not None else None,
        "canonical_code": str(row["canonical_code"]),
        "source_paths": source_paths,
        "target_root_code": str(row["target_root_code"]),
        "target_dir_rel": str(row["target_dir_rel"]),
        "cleanup_source": bool(row["cleanup_source"]),
        "status": str(row["status"]),
        "phase": row["phase"],
        "total_files": int(row["total_files"] or 0),
        "completed_files": int(row["completed_files"] or 0),
        "total_bytes": total_bytes,
        "transferred_bytes": transferred,
        "progress_pct": pct,
        "current_file": row["current_file"],
        "speed_mbps": float(row["speed_mbps"]) if row["speed_mbps"] is not None else None,
        "duration_sec": float(row["duration_sec"]) if row["duration_sec"] is not None else None,
        "cover_action": row["cover_action"],
        "result_summary": row["result_summary"],
        "error_message": row["error_message"],
        "files_detail": files_detail,
        "created_at": row["created_at"],
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
    }


def list_transfer_jobs(
    conn: sqlite3.Connection,
    *,
    q: str = "",
    status: str = "all",
    target_root: str = "",
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    page = max(1, int(page or 1))
    page_size = max(1, min(int(page_size or 20), 100))

    where: list[str] = ["1 = 1"]
    params: list[Any] = []
    q_clean = (q or "").strip()
    if q_clean:
        like = f"%{q_clean}%"
        where.append(
            "(canonical_code LIKE ? OR source_paths_json LIKE ? OR target_dir_rel LIKE ? OR COALESCE(error_message, '') LIKE ?)"
        )
        params.extend([like, like, like, like])

    st = (status or "all").strip().lower()
    if st == "active":
        where.append("status IN ('queued', 'running')")
    elif st == "failed":
        where.append("status IN ('failed', 'interrupted')")
    elif st in ("queued", "running", "completed", "interrupted"):
        where.append("status = ?")
        params.append(st)

    tr = (target_root or "").strip().upper()
    if tr and tr != "ALL":
        where.append("UPPER(target_root_code) = ?")
        params.append(tr)

    where_sql = " AND ".join(where)
    total = int(conn.execute(f"SELECT COUNT(*) FROM transfer_jobs WHERE {where_sql}", params).fetchone()[0] or 0)
    active_count = int(
        conn.execute("SELECT COUNT(*) FROM transfer_jobs WHERE status IN ('queued', 'running')").fetchone()[0] or 0
    )

    offset = (page - 1) * page_size
    rows = conn.execute(
        f"""
        SELECT * FROM transfer_jobs
        WHERE {where_sql}
        ORDER BY job_id DESC
        LIMIT ? OFFSET ?
        """,
        [*params, page_size, offset],
    ).fetchall()

    total_pages = max(1, (total + page_size - 1) // page_size)
    return {
        "items": [_row_to_job_dict(r) for r in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "active_count": active_count,
    }


def get_transfer_job(conn: sqlite3.Connection, job_id: int) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM transfer_jobs WHERE job_id = ?", (job_id,)).fetchone()
    return _row_to_job_dict(row) if row else None


@dataclass
class _QueuedIntakeJob:
    job_id: int
    video_id: int
    canonical_code: str
    source_rel_paths: list[str]
    target_root_code: str
    target_dir_rel: str
    cover_target_dir_rel: str
    cleanup_source: bool


class TransferJobManager:
    """單工 FIFO 背景搬移佇列與永久紀錄管理器（避免多檔同時寫爆 CIFS）。"""

    def __init__(self, settings: EvaSettings, *, readonly: bool = False) -> None:
        self.settings = settings
        self.readonly = readonly
        self._queue: queue.Queue[_QueuedIntakeJob] = queue.Queue()
        self._worker_lock = threading.Lock()
        self._worker_thread: threading.Thread | None = None
        self._logger = EvaLogger(program="eva-intake", min_level="info")

        if not self.readonly and self.settings.db_path.is_file():
            try:
                conn = connect_db(
                    self.settings.db_path,
                    busy_timeout_ms=self.settings.busy_timeout_ms,
                    read_only=False,
                )
                try:
                    ensure_transfer_jobs_table(conn)
                    stale = mark_stale_transfer_jobs_interrupted(conn, now_utc8_str())
                    if stale > 0:
                        self._logger.warning(f"已將 {stale} 筆重啟殘留搬移任務標記為 interrupted")
                finally:
                    conn.close()
            except Exception as exc:
                self._logger.error(f"初始化 transfer_jobs 失敗：{type(exc).__name__}: {exc}")

    def _ensure_worker_started(self) -> None:
        with self._worker_lock:
            if self._worker_thread is not None and self._worker_thread.is_alive():
                return
            self._worker_thread = threading.Thread(
                target=self._worker_loop,
                name="eva-transfer-worker",
                daemon=True,
            )
            self._worker_thread.start()

    def _worker_loop(self) -> None:
        while True:
            task = self._queue.get()
            try:
                self._run_intake_job(task)
            except Exception as exc:
                self._logger.error(f"搬移任務 #{task.job_id} 未預期例外：{type(exc).__name__}: {exc}")
            finally:
                self._queue.task_done()

    def _connect(self, *, read_only: bool = False) -> sqlite3.Connection:
        return connect_db(
            self.settings.db_path,
            busy_timeout_ms=self.settings.busy_timeout_ms,
            read_only=read_only,
        )

    def submit_intake(
        self,
        video_id: int,
        source_rel_paths: list[str],
        *,
        cleanup_source: bool = True,
        sync: bool = False,
    ) -> dict[str, Any]:
        if self.readonly:
            raise PermissionError("目前為唯讀查詢模式，已停用入庫與寫入操作")

        if not source_rel_paths:
            raise ValueError("請至少選擇一個要入庫的來源目錄或檔案")

        inbox_resolved = self.settings.inbox_dir.resolve()
        conn = self._connect(read_only=False)
        try:
            ensure_transfer_jobs_table(conn)
            preview = preview_video_intake(conn, self.settings, video_id)
            if not preview["inbox_exists"]:
                raise ValueError(f"下載來源目錄不存在或無法存取：{preview['inbox_dir']}")
            if not preview["target_mounted"]:
                raise ValueError(
                    f"目標儲存池 {preview['target_root_code']} 未掛載或離線，無法執行入庫"
                )

            cand_by_rel = {c["source_rel_path"]: c for c in preview["candidates"]}
            selected: list[dict[str, Any]] = []
            norm_rels: list[str] = []
            for raw_rel in source_rel_paths:
                rel = str(raw_rel or "").replace("\\", "/").strip().strip("/")
                if not rel or ".." in PurePosixPath(rel).parts:
                    raise ValueError(f"不合法的來源相對路徑：{raw_rel}")
                target_abs = (inbox_resolved / rel).resolve()
                try:
                    target_abs.relative_to(inbox_resolved)
                except ValueError as exc:
                    raise ValueError(f"來源路徑超出允許目錄範圍：{raw_rel}") from exc
                if rel not in cand_by_rel:
                    raise ValueError(f"來源項目已變更或不符合番號條件：{rel}")
                cand = cand_by_rel[rel]
                if cand["has_incomplete"]:
                    raise ValueError(f"來源仍在下載中（偵測到未完成檔案）：{rel}")
                if cand["move_file_count"] <= 0:
                    raise ValueError(f"來源無可搬移的影片／字幕／封面檔案：{rel}")
                if rel not in norm_rels:
                    norm_rels.append(rel)
                    selected.append(cand)

            total_files = sum(int(c["move_file_count"]) for c in selected)
            total_bytes = sum(int(c["move_total_bytes"]) for c in selected)
            now = now_utc8_str()
            cur = conn.execute(
                """
                INSERT INTO transfer_jobs (
                    job_type, video_id, canonical_code, source_paths_json,
                    target_root_code, target_dir_rel, cleanup_source,
                    status, phase, total_files, completed_files, total_bytes, transferred_bytes,
                    created_at
                ) VALUES ('intake', ?, ?, ?, ?, ?, ?, 'queued', '排隊中', ?, 0, ?, 0, ?)
                """,
                (
                    int(preview["video_id"]),
                    str(preview["canonical_code"]),
                    json.dumps(norm_rels, ensure_ascii=False),
                    str(preview["target_root_code"]),
                    str(preview["target_dir_rel"]),
                    1 if cleanup_source else 0,
                    total_files,
                    total_bytes,
                    now,
                ),
            )
            job_id = int(cur.lastrowid)
            conn.commit()
            job = get_transfer_job(conn, job_id)
        finally:
            conn.close()

        task = _QueuedIntakeJob(
            job_id=job_id,
            video_id=int(preview["video_id"]),
            canonical_code=str(preview["canonical_code"]),
            source_rel_paths=norm_rels,
            target_root_code=str(preview["target_root_code"]),
            target_dir_rel=str(preview["target_dir_rel"]),
            cover_target_dir_rel=str(preview["cover_target_dir_rel"]),
            cleanup_source=bool(cleanup_source),
        )
        if sync:
            self._run_intake_job(task)
            conn = self._connect(read_only=True)
            try:
                return get_transfer_job(conn, job_id) or {}
            finally:
                conn.close()

        self._ensure_worker_started()
        self._queue.put(task)
        assert job is not None
        return job

    def _update_job(self, job_id: int, **fields: Any) -> None:
        if not fields:
            return
        cols = ", ".join(f"{k} = ?" for k in fields)
        vals = list(fields.values()) + [job_id]
        conn = self._connect(read_only=False)
        try:
            conn.execute(f"UPDATE transfer_jobs SET {cols} WHERE job_id = ?", vals)
            conn.commit()
        finally:
            conn.close()

    def _run_intake_job(self, task: _QueuedIntakeJob) -> None:
        t_job0 = time.perf_counter()
        started_at = now_utc8_str()
        self._update_job(
            task.job_id,
            status="running",
            phase="準備搬移",
            started_at=started_at,
        )

        inbox_dir = self.settings.inbox_dir.resolve()
        moved_records: list[dict[str, Any]] = []
        skipped_junk: list[dict[str, Any]] = []
        cover_paths_for_thumbs: list[tuple[Path, str]] = []
        cover_action = "保留既有封面"

        transferred_total = 0
        completed_files = 0
        last_flush = 0.0

        def make_progress_cb(file_name: str, file_size: int):
            file_done = 0

            def _cb(delta: int, stage: str) -> None:
                nonlocal transferred_total, file_done, last_flush
                if delta > 0:
                    file_done += delta
                    transferred_total += delta
                now_mono = time.perf_counter()
                if stage == "verifying" or stage == "renamed" or (now_mono - last_flush >= 0.45):
                    elapsed = max(0.001, now_mono - t_job0)
                    speed = round((transferred_total / (1024 * 1024)) / elapsed, 2)
                    phase_label = (
                        "SHA-256 校驗中"
                        if stage == "verifying"
                        else ("原子搬移中" if stage == "renamed" else "跨池複製中")
                    )
                    last_flush = now_mono
                    try:
                        self._update_job(
                            task.job_id,
                            phase=phase_label,
                            current_file=file_name,
                            transferred_bytes=transferred_total,
                            speed_mbps=speed,
                        )
                    except Exception:
                        pass

            return _cb

        try:
            # 讀取目前儲存池路徑與既有相對路徑集合（防覆蓋）
            conn = self._connect(read_only=False)
            try:
                root_ids = ensure_storage_roots(conn, self.settings)
                conn.commit()
                target_root_id, target_runtime_base, target_mounted, _ = _resolve_root_runtime_and_mount(
                    conn, self.settings, task.target_root_code
                )
                if not target_mounted or target_root_id is None:
                    raise RuntimeError(f"目標儲存池 {task.target_root_code} 未掛載或離線")

                cover_root_id = root_ids.get("EVA_COVERS")
                if cover_root_id is None:
                    raise RuntimeError("mv.db 缺少 EVA_COVERS 儲存池定義")

                existing_target_rels = {
                    str(r["relative_path"]).lower()
                    for r in conn.execute(
                        "SELECT relative_path FROM media_files WHERE storage_root_id = ? AND status = 'present'",
                        (target_root_id,),
                    ).fetchall()
                }
                existing_cover_rels = {
                    str(r["relative_path"]).lower()
                    for r in conn.execute(
                        "SELECT relative_path FROM media_files WHERE storage_root_id = ? AND status = 'present'",
                        (cover_root_id,),
                    ).fetchall()
                }
                has_existing_cover = (
                    int(
                        conn.execute(
                            "SELECT COUNT(*) FROM media_files WHERE video_id = ? AND asset_type IN ('cover', 'fanart') AND status = 'present'",
                            (task.video_id,),
                        ).fetchone()[0]
                        or 0
                    )
                    > 0
                )
                web_cov_row = conn.execute(
                    """
                    SELECT cover_url FROM video_sources
                    WHERE video_id = ? AND cover_url IS NOT NULL AND TRIM(cover_url) != ''
                    ORDER BY last_seen_at DESC, source ASC LIMIT 1
                    """,
                    (task.video_id,),
                ).fetchone()
                web_cover_url = str(web_cov_row["cover_url"]).strip() if web_cov_row else None
            finally:
                conn.close()

            # 預先重建候選檔案清單，確保執行時精準反映當下磁碟狀態
            source_entries: list[tuple[Path, str, dict[str, Any]]] = []
            for rel in task.source_rel_paths:
                abs_p = (inbox_dir / rel).resolve()
                abs_p.relative_to(inbox_dir)
                if not abs_p.exists():
                    raise FileNotFoundError(f"來源已不存在：{rel}")
                if abs_p.is_dir():
                    cand = _build_directory_candidate(abs_p, inbox_dir)
                    source_entries.append((abs_p, "directory", cand))
                else:
                    cand = _build_file_candidate(abs_p, inbox_dir)
                    source_entries.append((abs_p, "file", cand))
                if cand["has_incomplete"]:
                    raise RuntimeError(f"偵測到未完成下載檔，已中止入庫：{rel}")

            cover_dir_runtime = self.settings.cover_dir
            source_covers_moved = 0

            # 逐筆搬移影片／字幕／.nfo 與封面
            for src_abs, kind, cand in source_entries:
                for junk in cand["junk_files"]:
                    skipped_junk.append({
                        "action": "skipped_junk",
                        "source_rel": junk["rel_path"],
                        "size_bytes": junk["size_bytes"],
                        "reason": "略過雜檔",
                    })

                for f_info in cand["nas_files"]:
                    f_src = (inbox_dir / f_info["rel_path"]).resolve()
                    f_src.relative_to(inbox_dir)
                    dst_rel = choose_non_duplicate_relpath(
                        task.target_dir_rel, f_info["name"], existing_target_rels
                    )
                    dst_abs = target_runtime_base / dst_rel
                    while dst_abs.exists():
                        p_tmp = PurePosixPath(dst_rel)
                        existing_target_rels.add(dst_rel.lower())
                        dst_rel = choose_non_duplicate_relpath(
                            task.target_dir_rel, p_tmp.name, existing_target_rels
                        )
                        dst_abs = target_runtime_base / dst_rel
                    existing_target_rels.add(dst_rel.lower())

                    mode, sha256_hex, file_elapsed = safe_move_file_with_progress(
                        f_src,
                        dst_abs,
                        progress_cb=make_progress_cb(f_info["name"], int(f_info["size_bytes"])),
                    )
                    st = dst_abs.stat()
                    qhash = compute_quick_hash(dst_abs)
                    completed_files += 1
                    f_speed = round(
                        (int(st.st_size) / (1024 * 1024)) / max(0.001, file_elapsed), 2
                    )
                    moved_records.append({
                        "action": "moved_nas",
                        "source_rel": f_info["rel_path"],
                        "dest_root_code": task.target_root_code,
                        "dest_rel": dst_rel,
                        "asset_type": f_info["asset_type"],
                        "size_bytes": int(st.st_size),
                        "mtime_ns": int(st.st_mtime_ns),
                        "inode": int(st.st_ino),
                        "dev_id": int(st.st_dev),
                        "sha256": sha256_hex,
                        "quick_hash": qhash,
                        "move_mode": mode,
                        "duration_sec": round(file_elapsed, 2),
                        "speed_mbps": f_speed,
                    })
                    self._update_job(
                        task.job_id,
                        completed_files=completed_files,
                        transferred_bytes=transferred_total,
                    )

                for c_info in cand["cover_files"]:
                    c_src = (inbox_dir / c_info["rel_path"]).resolve()
                    c_src.relative_to(inbox_dir)
                    dst_rel = choose_non_duplicate_relpath(
                        task.cover_target_dir_rel, c_info["name"], existing_cover_rels
                    )
                    dst_abs = cover_dir_runtime / dst_rel
                    while dst_abs.exists():
                        existing_cover_rels.add(dst_rel.lower())
                        dst_rel = choose_non_duplicate_relpath(
                            task.cover_target_dir_rel, c_info["name"], existing_cover_rels
                        )
                        dst_abs = cover_dir_runtime / dst_rel
                    existing_cover_rels.add(dst_rel.lower())

                    mode, sha256_hex, file_elapsed = safe_move_file_with_progress(
                        c_src,
                        dst_abs,
                        progress_cb=make_progress_cb(c_info["name"], int(c_info["size_bytes"])),
                    )
                    st = dst_abs.stat()
                    qhash = compute_quick_hash(dst_abs)
                    completed_files += 1
                    source_covers_moved += 1
                    cover_paths_for_thumbs.append((dst_abs, dst_rel))
                    moved_records.append({
                        "action": "moved_cover",
                        "source_rel": c_info["rel_path"],
                        "dest_root_code": "EVA_COVERS",
                        "dest_rel": dst_rel,
                        "asset_type": "cover",
                        "size_bytes": int(st.st_size),
                        "mtime_ns": int(st.st_mtime_ns),
                        "inode": int(st.st_ino),
                        "dev_id": int(st.st_dev),
                        "sha256": sha256_hex,
                        "quick_hash": qhash,
                        "move_mode": mode,
                        "duration_sec": round(file_elapsed, 2),
                        "speed_mbps": round(
                            (int(st.st_size) / (1024 * 1024)) / max(0.001, file_elapsed), 2
                        ),
                    })
                    self._update_job(
                        task.job_id,
                        completed_files=completed_files,
                        transferred_bytes=transferred_total,
                    )

            # 封面補抓（來源無封面且 EVA_COVERS 尚無封面時，嘗試自 web_cover_url 下載）
            downloaded_cover: dict[str, Any] | None = None
            if source_covers_moved > 0:
                cover_action = f"已歸檔來源封面 {source_covers_moved} 張至 EVA_COVERS"
            elif not has_existing_cover and web_cover_url:
                self._update_job(task.job_id, phase="補抓遠端封面中")
                ext = PurePosixPath(web_cover_url.split("?", 1)[0]).suffix.lower()
                if ext not in (".jpg", ".jpeg", ".png", ".webp"):
                    ext = ".jpg"
                cov_filename = f"{task.canonical_code}-cover{ext}"
                cov_dst_rel = choose_non_duplicate_relpath(
                    task.cover_target_dir_rel, cov_filename, existing_cover_rels
                )
                cov_dst_abs = cover_dir_runtime / cov_dst_rel
                client = HttpClient(
                    proxy=self.settings.http_proxy or None,
                    timeout=self.settings.http_timeout_sec,
                    delay_sec=0.1,
                )
                ok, _, info_msg = download_and_validate_cover(client, web_cover_url, cov_dst_abs)
                if ok and cov_dst_abs.is_file():
                    st = cov_dst_abs.stat()
                    downloaded_cover = {
                        "action": "downloaded_cover",
                        "source_rel": web_cover_url,
                        "dest_root_code": "EVA_COVERS",
                        "dest_rel": cov_dst_rel,
                        "asset_type": "cover",
                        "size_bytes": int(st.st_size),
                        "mtime_ns": int(st.st_mtime_ns),
                        "inode": int(st.st_ino),
                        "dev_id": int(st.st_dev),
                        "sha256": None,
                        "quick_hash": compute_quick_hash(cov_dst_abs),
                        "move_mode": "http_download",
                        "duration_sec": 0.0,
                        "speed_mbps": None,
                    }
                    cover_paths_for_thumbs.append((cov_dst_abs, cov_dst_rel))
                    cover_action = f"已補抓遠端封面至 EVA_COVERS（{info_msg}）"
                else:
                    cover_action = f"來源無封面（補抓失敗：{info_msg}）"
            elif not has_existing_cover:
                cover_action = "來源無封面且無遠端封面連結"

            # 產生鏡像 WebP 縮圖快取
            if cover_paths_for_thumbs and pillow_available():
                self._update_job(task.job_id, phase="產生 WebP 縮圖中")
                for c_abs, c_rel in cover_paths_for_thumbs:
                    for w in DEFAULT_THUMB_WIDTHS:
                        try:
                            cache_file = build_thumb_cache_path(
                                self.settings.thumb_cache_dir, c_rel, w
                            )
                            generate_webp_thumb(c_abs, cache_file, w)
                        except Exception as exc:
                            self._logger.warning(f"產生縮圖失敗 {c_rel} w={w}: {exc}")

            # 寫入資料庫（短交易，維持 Append-Only Provenance 與 Metadata 鎖定保護）
            self._update_job(task.job_id, phase="更新資料庫索引中")
            batch_id = f"intake_{task.job_id}"
            now = now_utc8_str()
            all_db_records = moved_records + ([downloaded_cover] if downloaded_cover else [])
            conn = self._connect(read_only=False)
            try:
                with EvaWriter(conn=conn, auto_fts=False) as writer:
                    root_map = {
                        str(r["root_code"]): int(r["root_id"])
                        for r in conn.execute("SELECT root_code, root_id FROM storage_roots")
                    }
                    for rec in all_db_records:
                        dest_rid = root_map[rec["dest_root_code"]]
                        is_prim = 0
                        if rec["asset_type"] == "cover" and not has_existing_cover:
                            is_prim = 1
                            has_existing_cover = True
                        file_id, to_loc_id = writer.upsert_media_file_and_location(
                            video_id=task.video_id,
                            storage_root_id=dest_rid,
                            relative_path=rec["dest_rel"],
                            size_bytes=rec["size_bytes"],
                            mtime_ns=rec["mtime_ns"],
                            inode=rec["inode"],
                            dev_id=rec["dev_id"],
                            sha256=rec["sha256"],
                            quick_hash=rec["quick_hash"],
                            asset_type=rec["asset_type"],
                            is_primary=is_prim,
                            evidence_source="web_intake",
                            origin_tag="aria2_inbox",
                            ts=now,
                        )
                        conn.execute(
                            """
                            INSERT INTO location_transitions (
                                video_id, file_id, from_location_id, to_location_id,
                                granularity, action, batch_id, sha256, quick_hash,
                                duration_sec, speed_mbps, occurred_at, note
                            ) VALUES (?, ?, NULL, ?, 'file', 'initial_import', ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                task.video_id,
                                file_id,
                                to_loc_id,
                                batch_id,
                                rec["sha256"],
                                rec["quick_hash"],
                                rec["duration_sec"],
                                rec["speed_mbps"],
                                now,
                                f"Aria2 入庫來源：{rec['source_rel']} ({rec['move_mode']})",
                            ),
                        )
                        sync_location_fts(conn, to_loc_id)
                    sync_video_fts(conn, task.video_id)
                conn.commit()
            finally:
                conn.close()

            # 清理來源空目錄／殘留雜檔（嚴格保護 inbox_dir 根目錄）
            cleaned_paths: list[str] = []
            if task.cleanup_source:
                self._update_job(task.job_id, phase="清理來源目錄中")
                for src_abs, kind, _ in source_entries:
                    try:
                        src_resolved = src_abs.resolve()
                        src_resolved.relative_to(inbox_dir)
                        if src_resolved == inbox_dir:
                            continue
                        if kind == "directory" and src_resolved.is_dir():
                            shutil.rmtree(src_resolved)
                            cleaned_paths.append(src_resolved.relative_to(inbox_dir).as_posix())
                        elif kind == "file":
                            # 清理父層已變空的目錄（嚴格停在 inbox_dir 以下）
                            parent = src_resolved.parent
                            while parent != inbox_dir:
                                parent.relative_to(inbox_dir)
                                if parent.is_dir() and not any(parent.iterdir()):
                                    parent.rmdir()
                                    cleaned_paths.append(parent.relative_to(inbox_dir).as_posix())
                                    parent = parent.parent
                                else:
                                    break
                    except Exception as exc:
                        self._logger.warning(f"清理來源失敗 {src_abs}: {exc}")

            total_elapsed = max(0.001, time.perf_counter() - t_job0)
            avg_speed = round((transferred_total / (1024 * 1024)) / total_elapsed, 2)
            nas_cnt = sum(1 for r in moved_records if r["action"] == "moved_nas")
            summary = f"已入庫 {nas_cnt} 檔至 {task.target_root_code}"
            if source_covers_moved > 0:
                summary += f"、封面 {source_covers_moved} 張至 EVA_COVERS"
            if skipped_junk:
                summary += f"、略過雜檔 {len(skipped_junk)} 筆"
            if cleaned_paths:
                summary += f"、已清理 {len(cleaned_paths)} 處來源"

            detail_payload = [
                {
                    "action": r["action"],
                    "source_rel": r["source_rel"],
                    "dest_root_code": r["dest_root_code"],
                    "dest_rel": r["dest_rel"],
                    "size_bytes": r["size_bytes"],
                    "move_mode": r["move_mode"],
                    "sha256": r["sha256"],
                    "duration_sec": r["duration_sec"],
                }
                for r in all_db_records
            ] + skipped_junk

            self._update_job(
                task.job_id,
                status="completed",
                phase="已完成",
                completed_files=completed_files,
                transferred_bytes=transferred_total,
                current_file=None,
                speed_mbps=avg_speed,
                duration_sec=round(total_elapsed, 2),
                cover_action=cover_action,
                result_summary=summary,
                error_message=None,
                files_detail_json=json.dumps(detail_payload, ensure_ascii=False),
                finished_at=now_utc8_str(),
            )
        except Exception as exc:
            total_elapsed = max(0.001, time.perf_counter() - t_job0)
            self._update_job(
                task.job_id,
                status="failed",
                phase="搬移失敗",
                duration_sec=round(total_elapsed, 2),
                error_message=f"{type(exc).__name__}: {exc}",
                files_detail_json=json.dumps(moved_records + skipped_junk, ensure_ascii=False),
                finished_at=now_utc8_str(),
            )
