"""NAS AVS 目錄（首字 A-Z）增量掃描、跨池搬移認領與消失留痕服務。"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3
from typing import TYPE_CHECKING

from eva.core.db import connect_db, ensure_storage_roots, sync_location_fts, sync_video_fts, to_sqlite_i64
from eva.core.eva_writer import EvaWriter, now_utc8_str
from eva.core.file_ops import compute_quick_hash
from eva.core.normalizer import (
    classify_asset_type,
    extract_code_from_filename,
    normalize_code,
    parse_filename_signals,
)
from eva.sources.local_nfo import parse_arzon_txt_file, parse_nfo_file

if TYPE_CHECKING:
    from eva.core.logger import EvaLogger
    from eva.core.settings import EvaSettings

_IGNORE_DIR_NAMES = {"@recycle", "#recycle", ".@__thumb", "@eadir", ".eva_dedup_quarantine", ".thumbs", ".git"}
_IGNORE_FILE_PREFIXES = ("._",)
_IGNORE_FILE_SUFFIXES = (".part", ".!qb", ".eva_tmp", ".tmp")
_SUFFIX_DIR_RE = re.compile(r"_\d{2,3}$")


def is_alpha_top_dir(name: str) -> bool:
    return bool(name) and name[0].isascii() and name[0].isalpha()


def should_skip_dir(name: str) -> bool:
    low = name.lower()
    return low in _IGNORE_DIR_NAMES or low.startswith(".") or low.startswith("@")


def should_skip_file(name: str) -> bool:
    low = name.lower()
    if low.startswith("."):
        return True
    if any(low.startswith(p) for p in _IGNORE_FILE_PREFIXES):
        return True
    if any(low.endswith(s) for s in _IGNORE_FILE_SUFFIXES):
        return True
    return False


def _folder_code_candidate(rel_dir: str) -> str | None:
    leaf = PurePosixPath(rel_dir).name
    stripped = _SUFFIX_DIR_RE.sub("", leaf)
    return extract_code_from_filename("", stripped) or (
        normalize_code(stripped) if re.match(r"^[A-Za-z0-9]{1,8}-\d{1,6}[A-Za-z]?$", stripped) else None
    )


@dataclass
class ScanReport:
    dry_run: bool
    avs_root: str
    alpha_only: bool
    top_dirs: list[str] = field(default_factory=list)
    disk_files: int = 0
    unchanged: int = 0
    updated_in_place: int = 0
    hash_backfilled: int = 0
    restored: int = 0
    moved_same_pool: int = 0
    moved_cross_pool: int = 0
    added_files: int = 0
    added_videos: int = 0
    added_by_type: dict[str, int] = field(default_factory=dict)
    marked_deleted: int = 0
    deleted_by_type: dict[str, int] = field(default_factory=dict)
    unidentified_created: int = 0
    safety_aborted: bool = False
    errors: int = 0


def run_scan(
    settings: EvaSettings,
    logger: EvaLogger,
    *,
    dry_run: bool = True,
    backfill_hash: bool = False,
) -> ScanReport:
    """增量掃描 EVA_AVS_ROOT（預設僅首字 A-Z 目錄）並與 mv.db 比對同步。"""
    started_at = now_utc8_str()
    avs_root = settings.avs_root
    report = ScanReport(
        dry_run=dry_run,
        avs_root=str(avs_root),
        alpha_only=settings.scan_alpha_only,
    )

    if not avs_root.is_dir():
        logger.error(f"掃描根目錄不存在或未掛載：{avs_root}")
        report.safety_aborted = True
        report.errors += 1
        return report

    conn = connect_db(settings.db_path, busy_timeout_ms=settings.busy_timeout_ms, read_only=dry_run)
    try:
        if dry_run:
            root_rows = {
                str(r["root_code"]): int(r["root_id"])
                for r in conn.execute("SELECT root_code, root_id FROM storage_roots")
            }
        else:
            root_rows = ensure_storage_roots(conn, settings)
            conn.commit()

        jcd_root_id = root_rows.get("JCD_AVS")
        csd_root_id = root_rows.get("CSD_VOL02")
        if jcd_root_id is None:
            raise RuntimeError("mv.db 缺少 storage_roots: JCD_AVS")

        # 載入既有 JCD_AVS（符合 A-Z 篩選範圍）與 CSD_VOL02 檔案索引
        def in_scope(rel_path: str) -> bool:
            if not settings.scan_alpha_only:
                return True
            first = rel_path.split("/", 1)[0] if rel_path else ""
            return is_alpha_top_dir(first)

        jcd_db: dict[str, dict] = {}
        jcd_present_in_scope = 0
        jcd_by_inode: dict[tuple[int, int, int], list[dict]] = defaultdict(list)
        jcd_missing_by_size_name: dict[tuple[int, str], list[dict]] = defaultdict(list)

        for r in conn.execute(
            "SELECT * FROM media_files WHERE storage_root_id = ?", (jcd_root_id,)
        ):
            rel = str(r["relative_path"])
            if not in_scope(rel):
                continue
            item = dict(r)
            jcd_db[rel] = item
            if item["status"] == "present":
                jcd_present_in_scope += 1
            if item["dev_id"] is not None and item["inode"] is not None and item["size_bytes"] is not None:
                jcd_by_inode[(int(item["dev_id"]), int(item["inode"]), int(item["size_bytes"]))].append(item)
            if item["status"] in ("missing", "deleted") and item["size_bytes"] is not None:
                jcd_missing_by_size_name[(int(item["size_bytes"]), str(item["filename"]).lower())].append(item)

        csd_by_size_name: dict[tuple[int, str], list[dict]] = defaultdict(list)
        csd_by_vid_size: dict[tuple[int, int], list[dict]] = defaultdict(list)
        if csd_root_id is not None:
            for r in conn.execute(
                "SELECT * FROM media_files WHERE storage_root_id = ? AND status = 'present'",
                (csd_root_id,),
            ):
                item = dict(r)
                if item["size_bytes"] is not None:
                    sz = int(item["size_bytes"])
                    csd_by_size_name[(sz, str(item["filename"]).lower())].append(item)
                    csd_by_vid_size[(int(item["video_id"]), sz)].append(item)

        # 載入 file_code_overrides 與番號對映
        overrides: dict[str, str] = {
            str(r["relative_path"]).lower(): str(r["override_code"])
            for r in conn.execute(
                "SELECT relative_path, override_code FROM file_code_overrides WHERE storage_root_id = ?",
                (jcd_root_id,),
            )
        }
        code_to_vid: dict[str, int] = {
            str(r["canonical_code"]): int(r["video_id"])
            for r in conn.execute(
                "SELECT canonical_code, video_id FROM videos WHERE canonical_code IS NOT NULL AND merged_into_video_id IS NULL"
            )
        }
        alias_to_vid: dict[str, int] = {}
        for r in conn.execute(
            """
            SELECT UPPER(a.alias_code) AS ac, a.video_id
            FROM video_code_aliases a
            JOIN videos v ON v.video_id = a.video_id
            WHERE v.merged_into_video_id IS NULL
            """
        ):
            alias_to_vid.setdefault(str(r["ac"]), int(r["video_id"]))

        # Phase A：遞迴走訪磁碟 A-Z 目錄
        top_entries = sorted(os.listdir(avs_root))
        selected_tops = []
        for entry in top_entries:
            full = avs_root / entry
            if not full.is_dir():
                continue
            if should_skip_dir(entry):
                continue
            if settings.scan_alpha_only and not is_alpha_top_dir(entry):
                continue
            selected_tops.append(entry)
        report.top_dirs = selected_tops
        logger.info(
            f"開始掃描 {avs_root}（範圍：{len(selected_tops)} 個頂層目錄，dry_run={dry_run}）"
        )

        disk_entries: dict[str, tuple[Path, os.stat_result]] = {}
        for top in selected_tops:
            top_path = avs_root / top
            for dirpath, dirnames, filenames in os.walk(top_path):
                dirnames[:] = sorted(d for d in dirnames if not should_skip_dir(d))
                rel_dir = os.path.relpath(dirpath, avs_root).replace(os.sep, "/")
                for fn in sorted(filenames):
                    if should_skip_file(fn):
                        continue
                    full = Path(dirpath) / fn
                    try:
                        st = full.stat()
                    except OSError:
                        report.errors += 1
                        continue
                    rel = f"{rel_dir}/{fn}"
                    disk_entries[rel] = (full, st)

        report.disk_files = len(disk_entries)

        # 未掛載安全保護（Safety Guard）
        if report.disk_files == 0 and jcd_present_in_scope >= 10:
            logger.error(
                f"觸發安全保護：磁碟回傳 0 檔，但 DB 預期 {jcd_present_in_scope} 筆 present 檔，中止執行！"
            )
            report.safety_aborted = True
            report.errors += 1
            return report

        writer = None if dry_run else EvaWriter(conn=conn, auto_fts=False)
        touched_vids: set[int] = set()
        touched_locs: set[int] = set()
        new_by_dir: dict[str, list[tuple[str, Path, os.stat_result]]] = defaultdict(list)
        matched_db_rels: set[str] = set()
        consumed_move_file_ids: set[int] = set()
        batch_id = f"scan_{started_at.replace(':', '').replace('-', '').replace(' ', '_')}"

        # Phase A2：比對既有路徑
        for rel, (full, st) in disk_entries.items():
            db_row = jcd_db.get(rel)
            if db_row is None:
                parent_rel = str(PurePosixPath(rel).parent)
                new_by_dir[parent_rel].append((rel, full, st))
                continue

            matched_db_rels.add(rel)
            same_size = db_row["size_bytes"] is not None and int(db_row["size_bytes"]) == st.st_size
            same_mtime = db_row["mtime_ns"] is not None and int(db_row["mtime_ns"]) == st.st_mtime_ns
            need_backfill = backfill_hash and (db_row["quick_hash"] is None or db_row["inode"] is None)

            if db_row["status"] in ("missing", "deleted"):
                report.restored += 1
                if not dry_run and writer is not None:
                    qhash = compute_quick_hash(full) if (backfill_hash and classify_asset_type(rel) == "video") else None
                    _, loc_id = writer.upsert_media_file_and_location(
                        video_id=int(db_row["video_id"]),
                        storage_root_id=jcd_root_id,
                        relative_path=rel,
                        size_bytes=st.st_size,
                        mtime_ns=st.st_mtime_ns,
                        inode=st.st_ino,
                        dev_id=st.st_dev,
                        quick_hash=qhash,
                        evidence_source="nas_scanner",
                        ts=started_at,
                    )
                    writer.add_location_transition(
                        video_id=int(db_row["video_id"]),
                        file_id=int(db_row["file_id"]),
                        from_location_id=db_row["current_location_id"],
                        to_location_id=loc_id,
                        granularity="file",
                        action="restore",
                        batch_id=batch_id,
                        occurred_at=started_at,
                        note="檔案於原路徑復現",
                    )
                    touched_vids.add(int(db_row["video_id"]))
                    touched_locs.add(loc_id)
            elif same_size and (same_mtime or db_row["mtime_ns"] is None):
                report.unchanged += 1
                if need_backfill or db_row["mtime_ns"] is None or db_row["inode"] is None:
                    if backfill_hash or db_row["inode"] is None:
                        report.hash_backfilled += 1
                    if not dry_run:
                        qhash = (
                            compute_quick_hash(full)
                            if (backfill_hash and db_row["quick_hash"] is None and classify_asset_type(rel) == "video")
                            else None
                        )
                        conn.execute(
                            """
                            UPDATE media_files
                            SET mtime_ns = COALESCE(mtime_ns, ?),
                                inode = COALESCE(inode, ?),
                                dev_id = COALESCE(dev_id, ?),
                                quick_hash = COALESCE(?, quick_hash),
                                last_seen_at = ?
                            WHERE file_id = ?
                            """,
                            (to_sqlite_i64(st.st_mtime_ns), to_sqlite_i64(st.st_ino), to_sqlite_i64(st.st_dev), qhash, started_at, int(db_row["file_id"])),
                        )
            else:
                report.updated_in_place += 1
                if not dry_run and writer is not None:
                    qhash = compute_quick_hash(full) if (backfill_hash and classify_asset_type(rel) == "video") else None
                    _, loc_id = writer.upsert_media_file_and_location(
                        video_id=int(db_row["video_id"]),
                        storage_root_id=jcd_root_id,
                        relative_path=rel,
                        size_bytes=st.st_size,
                        mtime_ns=st.st_mtime_ns,
                        inode=st.st_ino,
                        dev_id=st.st_dev,
                        quick_hash=qhash,
                        evidence_source="nas_scanner",
                        ts=started_at,
                    )
                    touched_vids.add(int(db_row["video_id"]))
                    touched_locs.add(loc_id)

        # 建立目錄既有 sibling video_id 對映
        dir_existing_vid: dict[str, int] = {}
        for rel, row in jcd_db.items():
            if row["status"] == "present":
                parent_rel = str(PurePosixPath(rel).parent)
                dir_existing_vid.setdefault(parent_rel, int(row["video_id"]))

        # Phase B + D：處理磁碟新增路徑（先做同池/跨池搬移認領，再做新增入庫）
        dry_seen_codes: dict[str, int] = {}
        next_dry_vid = -1

        def resolve_vid_for_entry(parent_rel: str, rel: str, full: Path, local_meta_code: str | None) -> tuple[int, bool]:
            nonlocal next_dry_vid
            # 1. override
            ov = overrides.get(rel.lower())
            candidates: list[str] = []
            if ov:
                candidates.append(normalize_code(ov))
            # 2. 檔名番號
            fc = extract_code_from_filename(full.name)
            if fc:
                candidates.append(fc)
            # 3. 本地 .nfo / .txt
            if local_meta_code:
                candidates.append(normalize_code(local_meta_code))
            # 4. 資料夾名稱番號
            dc = _folder_code_candidate(parent_rel)
            if dc:
                candidates.append(dc)

            for c in candidates:
                if not c:
                    continue
                if c in code_to_vid:
                    return code_to_vid[c], False
                if c in alias_to_vid:
                    return alias_to_vid[c], False
                if c in dry_seen_codes:
                    return dry_seen_codes[c], False

            # 5. 同目錄既有 sibling
            if parent_rel in dir_existing_vid:
                return dir_existing_vid[parent_rel], False

            # 6. 依最佳候選番號新建 coded video；無番號則建 unidentified
            chosen_code = next((c for c in candidates if c), None)
            if dry_run:
                vid = next_dry_vid
                next_dry_vid -= 1
                if chosen_code:
                    dry_seen_codes[chosen_code] = vid
                    report.added_videos += 1
                else:
                    report.unidentified_created += 1
                    report.added_videos += 1
                dir_existing_vid[parent_rel] = vid
                return vid, True

            assert writer is not None
            if chosen_code:
                vid, created = writer.find_or_create_coded_video(
                    chosen_code, metadata_source="nas_scanner", ts=started_at
                )
                code_to_vid[chosen_code] = vid
                if created:
                    report.added_videos += 1
            else:
                vid = writer.create_uncoded_video(
                    code_status="unidentified",
                    title=full.stem,
                    notes=f"掃描發現：{rel}",
                    metadata_source="nas_scanner",
                )
                report.unidentified_created += 1
                report.added_videos += 1
            dir_existing_vid[parent_rel] = vid
            touched_vids.add(vid)
            return vid, True

        for parent_rel in sorted(new_by_dir.keys()):
            entries = new_by_dir[parent_rel]
            # 影片優先於封面/字幕處理，並先讀取目錄下 .nfo/.txt 提示
            local_meta_code: str | None = None
            for _, full, _ in entries:
                ext = full.suffix.lower()
                if ext == ".nfo":
                    pm = parse_nfo_file(full)
                    if pm and pm.raw_code:
                        local_meta_code = pm.raw_code
                        break
                elif ext == ".txt" and local_meta_code is None:
                    pm = parse_arzon_txt_file(full)
                    if pm and pm.raw_code:
                        local_meta_code = pm.raw_code

            entries_sorted = sorted(
                entries,
                key=lambda x: (0 if classify_asset_type(x[0]) == "video" else 1, x[0]),
            )

            for rel, full, st in entries_sorted:
                atype = classify_asset_type(rel)
                fn_low = full.name.lower()

                # Tier 1：同池 (dev_id, inode, size_bytes) 搬移認領
                move_cand = None
                move_kind = None
                ino_matches = [
                    c for c in jcd_by_inode.get((to_sqlite_i64(st.st_dev), to_sqlite_i64(st.st_ino), st.st_size), [])
                    if int(c["file_id"]) not in consumed_move_file_ids
                    and str(c["relative_path"]) not in disk_entries
                ]
                if len(ino_matches) == 1:
                    move_cand = ino_matches[0]
                    move_kind = "same_pool"

                # Tier 2：跨池搬移認領（CSD_VOL02 -> JCD_AVS，關鍵！）
                if move_cand is None and csd_root_id is not None and atype == "video":
                    csd_matches = [
                        c for c in csd_by_size_name.get((st.st_size, fn_low), [])
                        if int(c["file_id"]) not in consumed_move_file_ids
                    ]
                    if len(csd_matches) == 1:
                        move_cand = csd_matches[0]
                        move_kind = "cross_pool"
                    else:
                        # Fallback：依 (resolved_video_id, size_bytes) 匹配 CSD_VOL02
                        folder_code = _folder_code_candidate(parent_rel)
                        hint_vid = (
                            code_to_vid.get(folder_code or "")
                            or alias_to_vid.get((folder_code or "").upper())
                        )
                        if hint_vid is not None:
                            vid_matches = [
                                c for c in csd_by_vid_size.get((hint_vid, st.st_size), [])
                                if int(c["file_id"]) not in consumed_move_file_ids
                            ]
                            if len(vid_matches) == 1:
                                move_cand = vid_matches[0]
                                move_kind = "cross_pool"

                # Tier 3：同池 missing/deleted 檔以 (size_bytes, filename) 復現搬移
                if move_cand is None and atype == "video":
                    miss_matches = [
                        c for c in jcd_missing_by_size_name.get((st.st_size, fn_low), [])
                        if int(c["file_id"]) not in consumed_move_file_ids
                        and str(c["relative_path"]) not in disk_entries
                    ]
                    if len(miss_matches) == 1:
                        move_cand = miss_matches[0]
                        move_kind = "same_pool"

                if move_cand is not None:
                    fid = int(move_cand["file_id"])
                    consumed_move_file_ids.add(fid)
                    matched_db_rels.add(str(move_cand["relative_path"]))
                    dir_existing_vid.setdefault(parent_rel, int(move_cand["video_id"]))
                    if move_kind == "cross_pool":
                        report.moved_cross_pool += 1
                    else:
                        report.moved_same_pool += 1
                    if not dry_run and writer is not None:
                        qhash = compute_quick_hash(full) if (backfill_hash and atype == "video") else None
                        new_loc = writer.record_file_move(
                            file_id=fid,
                            new_root_id=jcd_root_id,
                            new_rel_path=rel,
                            action="detected_move",
                            size_bytes=st.st_size,
                            mtime_ns=st.st_mtime_ns,
                            inode=st.st_ino,
                            dev_id=st.st_dev,
                            quick_hash=qhash,
                            batch_id=batch_id,
                            evidence_source="nas_scanner",
                            note=f"掃描偵測搬移 ({move_kind}): {move_cand['relative_path']} -> {rel}",
                            ts=started_at,
                        )
                        touched_vids.add(int(move_cand["video_id"]))
                        touched_locs.add(new_loc)
                        if move_cand.get("current_location_id"):
                            touched_locs.add(int(move_cand["current_location_id"]))
                    continue

                # 真正新增檔案
                vid, _ = resolve_vid_for_entry(parent_rel, rel, full, local_meta_code)
                report.added_files += 1
                report.added_by_type[atype] = report.added_by_type.get(atype, 0) + 1
                if not dry_run and writer is not None:
                    qhash = compute_quick_hash(full) if (backfill_hash and atype == "video") else None
                    _, loc_id = writer.upsert_media_file_and_location(
                        video_id=vid,
                        storage_root_id=jcd_root_id,
                        relative_path=rel,
                        size_bytes=st.st_size,
                        mtime_ns=st.st_mtime_ns,
                        inode=st.st_ino,
                        dev_id=st.st_dev,
                        quick_hash=qhash,
                        asset_type=atype,
                        evidence_source="nas_scanner",
                        ts=started_at,
                    )
                    writer.ensure_physical_location(
                        video_id=vid,
                        file_id=None,
                        location_type="folder",
                        asset_type=None,
                        storage_root_id=jcd_root_id,
                        relative_path=parent_rel,
                        location_state="active",
                        evidence_source="nas_scanner",
                        ts=started_at,
                    )
                    touched_vids.add(vid)
                    touched_locs.add(loc_id)

        # Phase C：處理磁碟已消失的 JCD_AVS 舊紀錄（Append-Only 留痕）
        for rel, row in jcd_db.items():
            if row["status"] != "present":
                continue
            if rel in matched_db_rels:
                continue
            if int(row["file_id"]) in consumed_move_file_ids:
                continue
            atype = str(row["asset_type"])
            report.marked_deleted += 1
            report.deleted_by_type[atype] = report.deleted_by_type.get(atype, 0) + 1
            if not dry_run and writer is not None:
                writer.record_file_deleted(
                    file_id=int(row["file_id"]),
                    state="deleted",
                    action="delete",
                    batch_id=batch_id,
                    note="NAS 掃描未見此檔（保留歷史位置）",
                    ts=started_at,
                )
                touched_vids.add(int(row["video_id"]))
                if row.get("current_location_id"):
                    touched_locs.add(int(row["current_location_id"]))

        if not dry_run and writer is not None:
            for vid in touched_vids:
                sync_video_fts(conn, vid)
            for lid in touched_locs:
                sync_location_fts(conn, lid)
            writer.record_ingestion_run(
                runner_type="nas_scan",
                target=str(avs_root),
                started_at=started_at,
                status="completed",
                items_scanned=report.disk_files,
                items_added=report.added_files,
                items_updated=report.updated_in_place + report.restored,
                items_moved=report.moved_same_pool + report.moved_cross_pool,
                error_count=report.errors,
                summary={
                    "dry_run": False,
                    "added_videos": report.added_videos,
                    "added_by_type": report.added_by_type,
                    "deleted_by_type": report.deleted_by_type,
                    "marked_deleted": report.marked_deleted,
                    "moved_same_pool": report.moved_same_pool,
                    "moved_cross_pool": report.moved_cross_pool,
                },
            )
            conn.commit()
    finally:
        conn.close()

    tag = "預覽 (DRY-RUN)" if dry_run else "已寫入 mv.db"
    add_desc = ", ".join(f"{k}={v}" for k, v in sorted(report.added_by_type.items())) or "無"
    del_desc = ", ".join(f"{k}={v}" for k, v in sorted(report.deleted_by_type.items())) or "無"
    logger.summary(
        f"AVS A-Z 掃描完成 [{tag}]",
        [
            f"掃描根目錄：{report.avs_root}（頂層 {len(report.top_dirs)} 目錄，A-Z 限定={report.alpha_only}）",
            f"磁碟檔案總數：{report.disk_files}",
            f"未變動：{report.unchanged}（指紋/inode 回填：{report.hash_backfilled}）｜原地更新：{report.updated_in_place}｜復原：{report.restored}",
            f"搬移認領：同池 {report.moved_same_pool} 筆｜跨池 (含 CSD_VOL02→AVS) {report.moved_cross_pool} 筆",
            f"新增檔案：{report.added_files} 筆（{add_desc}）｜新建作品：{report.added_videos}（待識別：{report.unidentified_created}）",
            f"磁碟消失標記 deleted：{report.marked_deleted} 筆（{del_desc}，歷史位置已永久保留）",
            f"錯誤數：{report.errors}",
        ],
    )
    return report
