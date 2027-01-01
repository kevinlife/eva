"""SPA NAS 封面搬移服務：將 /vol02/.../AVS 圖片安全搬移至本機長開之 /vol1/1000/Share/AVS。

特性：
- 保留完全相同的目錄結構（包含 A-Z、0、!，除非指定 alpha_only）。
- 跨池搬移一律走 safe_move_file（.eva_tmp → size + SHA-256 校驗 → 原子更名 → 刪除原檔）。
- 支援冪等續傳：若目的檔已存在且 SHA-256 相同則直接移除來源重複檔；不同則自動防撞補 _001。
- mv.db 遵守「只增不刪」：舊 JCD_AVS 標記 moved_out、新 EVA_COVERS 設 active，追加 location_transitions(action='move')。
- 批次執行時關閉逐筆 auto_fts，結束後統一執行一次 rebuild_all_fts + wal_checkpoint(TRUNCATE)。
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path, PurePosixPath
import re
from typing import TYPE_CHECKING

from eva.core.db import connect_db, ensure_storage_roots, rebuild_all_fts
from eva.core.eva_writer import EvaWriter, now_utc8_str
from eva.core.file_ops import compute_sha256, safe_move_file
from eva.core.normalizer import (
    COVER_EXTS,
    choose_non_duplicate_relpath,
    extract_code_from_filename,
    format_size,
    normalize_code,
)
from eva.services.scanner import is_alpha_top_dir, should_skip_dir, should_skip_file

if TYPE_CHECKING:
    from eva.core.logger import EvaLogger
    from eva.core.settings import EvaSettings

_SUFFIX_DIR_RE = re.compile(r"_\d{2,3}$")
_ARZON_COVER_STEM_RE = re.compile(r"^(\d{5,8})L?(?:_C)?$", re.I)


@dataclass
class CoverMigrateReport:
    dry_run: bool
    src_root: str
    dst_root: str
    alpha_only: bool
    total_found: int = 0
    total_bytes: int = 0
    moved_files: int = 0
    dedup_removed_src: int = 0
    already_exists_diff: int = 0
    db_linked_existing: int = 0
    db_new_linked: int = 0
    moved_unlinked: int = 0
    errors: int = 0


def _folder_code_candidate(rel_dir: str) -> str | None:
    leaf = PurePosixPath(rel_dir).name
    stripped = _SUFFIX_DIR_RE.sub("", leaf)
    return extract_code_from_filename("", stripped) or (
        normalize_code(stripped) if re.match(r"^[A-Za-z0-9]{1,8}-\d{1,6}[A-Za-z]?$", stripped) else None
    )


def _resolve_video_id_for_image(
    rel_path: str,
    rel_dir: str,
    filename: str,
    dir_to_vid: dict[str, int],
    code_to_vid: dict[str, int],
    alias_to_vid: dict[str, int],
) -> int | None:
    # 1. 同目錄既有 DB 影片/檔案對映
    if rel_dir in dir_to_vid:
        return dir_to_vid[rel_dir]
    # 2. Arzon 封面檔名（例如 1132875L.jpg -> 1132875）
    stem = PurePosixPath(filename).stem
    m_arzon = _ARZON_COVER_STEM_RE.match(stem)
    if m_arzon:
        aid = m_arzon.group(1).upper()
        if aid in alias_to_vid:
            return alias_to_vid[aid]
    # 3. 檔名抽取番號
    fc = extract_code_from_filename(filename)
    if fc:
        if fc in code_to_vid:
            return code_to_vid[fc]
        if fc in alias_to_vid:
            return alias_to_vid[fc]
    # 4. 資料夾名稱抽取番號
    dc = _folder_code_candidate(rel_dir)
    if dc:
        if dc in code_to_vid:
            return code_to_vid[dc]
        if dc in alias_to_vid:
            return alias_to_vid[dc]
    return None


def run_migrate_covers(
    settings: EvaSettings,
    logger: EvaLogger,
    *,
    dry_run: bool = True,
    alpha_only: bool = False,
) -> CoverMigrateReport:
    """將 SPA AVS 底下所有封面圖片安全搬移至 EVA_COVER_DIR（結構完全相同）。"""
    started_at = now_utc8_str()
    src_root = settings.avs_root
    dst_root = settings.cover_dir
    report = CoverMigrateReport(
        dry_run=dry_run,
        src_root=str(src_root),
        dst_root=str(dst_root),
        alpha_only=alpha_only,
    )

    if not src_root.is_dir():
        logger.error(f"來源目錄不存在或未掛載：{src_root}")
        report.errors += 1
        return report

    if not dry_run:
        dst_root.mkdir(parents=True, exist_ok=True)
        if not os.access(dst_root, os.W_OK):
            logger.error(f"目的目錄無寫入權限：{dst_root}")
            report.errors += 1
            return report

    conn = connect_db(settings.db_path, busy_timeout_ms=settings.busy_timeout_ms, read_only=dry_run)
    try:
        if dry_run:
            root_ids = {
                str(r["root_code"]): int(r["root_id"])
                for r in conn.execute("SELECT root_code, root_id FROM storage_roots")
            }
        else:
            root_ids = ensure_storage_roots(conn, settings)
            conn.commit()

        jcd_root_id = root_ids["JCD_AVS"]
        covers_root_id = root_ids.get("EVA_COVERS")

        # 預載 DB 對映索引
        jcd_files: dict[str, tuple[int, int]] = {}
        dir_to_vid: dict[str, int] = {}
        for r in conn.execute(
            "SELECT file_id, video_id, relative_path FROM media_files WHERE storage_root_id = ?",
            (jcd_root_id,),
        ):
            rel = str(r["relative_path"])
            fid, vid = int(r["file_id"]), int(r["video_id"])
            jcd_files[rel] = (fid, vid)
            parent = str(PurePosixPath(rel).parent)
            if parent and parent != ".":
                dir_to_vid.setdefault(parent, vid)

        existing_covers_rels: dict[str, int] = {}
        if covers_root_id is not None:
            for r in conn.execute(
                "SELECT relative_path, file_id FROM media_files WHERE storage_root_id = ?",
                (covers_root_id,),
            ):
                existing_covers_rels[str(r["relative_path"]).lower()] = int(r["file_id"])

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

        # 掃描 SPA 所有圖片檔
        top_dirs = [
            e for e in sorted(os.listdir(src_root))
            if (src_root / e).is_dir()
            and not should_skip_dir(e)
            and (not alpha_only or is_alpha_top_dir(e))
        ]
        images: list[tuple[str, str, str, Path, int]] = []
        for top in top_dirs:
            for dirpath, dirnames, filenames in os.walk(src_root / top):
                dirnames[:] = sorted(d for d in dirnames if not should_skip_dir(d))
                rel_dir = os.path.relpath(dirpath, src_root).replace(os.sep, "/")
                for fn in sorted(filenames):
                    if should_skip_file(fn):
                        continue
                    ext = Path(fn).suffix.lower()
                    if ext not in COVER_EXTS:
                        continue
                    full = Path(dirpath) / fn
                    try:
                        sz = full.stat().st_size
                    except OSError:
                        report.errors += 1
                        continue
                    rel = f"{rel_dir}/{fn}"
                    images.append((rel, rel_dir, fn, full, sz))

        report.total_found = len(images)
        report.total_bytes = sum(x[4] for x in images)
        logger.info(
            f"掃描到 {report.total_found} 張圖片（{format_size(report.total_bytes)}），來源={src_root} -> 目的={dst_root}（dry_run={dry_run}）"
        )

        if dry_run:
            for rel, rel_dir, fn, _, _ in images:
                dst_path = dst_root / rel
                if dst_path.exists():
                    report.already_exists_diff += 1
                if rel in jcd_files:
                    report.db_linked_existing += 1
                else:
                    vid = _resolve_video_id_for_image(
                        rel, rel_dir, fn, dir_to_vid, code_to_vid, alias_to_vid
                    )
                    if vid is not None:
                        report.db_new_linked += 1
                    else:
                        report.moved_unlinked += 1
        else:
            assert covers_root_id is not None
            batch_id = f"cover_mig_{started_at.replace(':', '').replace('-', '').replace(' ', '_')}"
            writer = EvaWriter(conn=conn, auto_fts=False)
            pending_commit = 0

            for idx, (rel, rel_dir, fn, src_path, sz) in enumerate(images, start=1):
                dst_rel = rel
                dst_path = dst_root / dst_rel
                move_sha: str | None = None
                removed_dup = False

                try:
                    if dst_path.exists():
                        if dst_path.stat().st_size == sz:
                            src_sha = compute_sha256(src_path)
                            dst_sha = compute_sha256(dst_path)
                            if src_sha == dst_sha:
                                src_path.unlink()
                                move_sha = dst_sha
                                removed_dup = True
                                report.dedup_removed_src += 1
                            else:
                                # 內容不同：防撞改名搬移
                                existing_names = {
                                    f"{rel_dir}/{x}".lower() for x in os.listdir(dst_root / rel_dir)
                                }
                                dst_rel = choose_non_duplicate_relpath(rel_dir, fn, existing_names)
                                dst_path = dst_root / dst_rel
                                _, move_sha = safe_move_file(src_path, dst_path)
                                report.moved_files += 1
                                report.already_exists_diff += 1
                        else:
                            existing_names = {
                                f"{rel_dir}/{x}".lower() for x in os.listdir(dst_root / rel_dir)
                            }
                            dst_rel = choose_non_duplicate_relpath(rel_dir, fn, existing_names)
                            dst_path = dst_root / dst_rel
                            _, move_sha = safe_move_file(src_path, dst_path)
                            report.moved_files += 1
                            report.already_exists_diff += 1
                    else:
                        _, move_sha = safe_move_file(src_path, dst_path)
                        report.moved_files += 1

                    # 更新 mv.db（只增不刪）
                    dst_st = dst_path.stat()
                    is_primary = 1 if PurePosixPath(dst_rel).stem.upper().endswith("L") else 0
                    if rel in jcd_files:
                        fid, _ = jcd_files[rel]
                        if dst_rel.lower() not in existing_covers_rels:
                            writer.record_file_move(
                                file_id=fid,
                                new_root_id=covers_root_id,
                                new_rel_path=dst_rel,
                                action="move",
                                size_bytes=dst_st.st_size,
                                mtime_ns=dst_st.st_mtime_ns,
                                inode=dst_st.st_ino,
                                dev_id=dst_st.st_dev,
                                sha256=move_sha,
                                batch_id=batch_id,
                                evidence_source="cover_migration",
                                note="搬移封面至本機長開 AVS 目錄",
                                ts=started_at,
                            )
                            existing_covers_rels[dst_rel.lower()] = fid
                        report.db_linked_existing += 1
                    else:
                        vid = _resolve_video_id_for_image(
                            rel, rel_dir, fn, dir_to_vid, code_to_vid, alias_to_vid
                        )
                        if vid is not None:
                            old_loc_id = writer.ensure_physical_location(
                                video_id=vid,
                                file_id=None,
                                location_type="file",
                                asset_type="cover",
                                storage_root_id=jcd_root_id,
                                relative_path=rel,
                                location_state="moved_out",
                                evidence_source="cover_migration",
                                size_bytes=sz,
                                sha256=move_sha,
                                ts=started_at,
                                note="搬移前位於 SPA AVS",
                            )
                            new_fid, new_loc_id = writer.upsert_media_file_and_location(
                                video_id=vid,
                                storage_root_id=covers_root_id,
                                relative_path=dst_rel,
                                size_bytes=dst_st.st_size,
                                mtime_ns=dst_st.st_mtime_ns,
                                inode=dst_st.st_ino,
                                dev_id=dst_st.st_dev,
                                sha256=move_sha,
                                asset_type="cover",
                                is_primary=is_primary,
                                evidence_source="cover_migration",
                                ts=started_at,
                            )
                            writer.add_location_transition(
                                video_id=vid,
                                file_id=new_fid,
                                from_location_id=old_loc_id,
                                to_location_id=new_loc_id,
                                granularity="file",
                                action="move",
                                batch_id=batch_id,
                                sha256=move_sha,
                                occurred_at=started_at,
                                note="封面搬移並新入庫至 EVA_COVERS",
                            )
                            existing_covers_rels[dst_rel.lower()] = new_fid
                            report.db_new_linked += 1
                        else:
                            report.moved_unlinked += 1
                            if not removed_dup:
                                logger.warning(f"已搬移但無法對應 video_id：{rel}")

                    pending_commit += 1
                    if pending_commit >= 500:
                        conn.commit()
                        pending_commit = 0
                    if idx % 2000 == 0 or idx == report.total_found:
                        logger.info(
                            f"進度：{idx}/{report.total_found}（搬移 {report.moved_files}｜既有去重 {report.dedup_removed_src}｜錯誤 {report.errors}）"
                        )
                except Exception as exc:
                    report.errors += 1
                    logger.error(f"搬移圖片失敗 {rel}：{type(exc).__name__}: {exc}")

            conn.commit()
            logger.info("正在重建 FTS5 全文索引並執行 WAL checkpoint...")
            v_fts, l_fts = rebuild_all_fts(conn)
            writer.record_ingestion_run(
                runner_type="cover_migration",
                target=f"{src_root} -> {dst_root}",
                started_at=started_at,
                status="completed" if report.errors == 0 else "completed_with_errors",
                items_scanned=report.total_found,
                items_added=report.db_new_linked,
                items_updated=report.db_linked_existing,
                items_moved=report.moved_files,
                error_count=report.errors,
                summary={
                    "total_bytes": report.total_bytes,
                    "moved_files": report.moved_files,
                    "dedup_removed_src": report.dedup_removed_src,
                    "already_exists_diff": report.already_exists_diff,
                    "db_linked_existing": report.db_linked_existing,
                    "db_new_linked": report.db_new_linked,
                    "moved_unlinked": report.moved_unlinked,
                    "videos_fts": v_fts,
                    "locations_fts": l_fts,
                },
            )
            conn.commit()
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        conn.close()

    tag = "預覽 (DRY-RUN)" if dry_run else "已執行"
    logger.summary(
        f"SPA 封面搬移報告 [{tag}]",
        [
            f"來源：{report.src_root} -> 目的：{report.dst_root}",
            f"掃描圖片：{report.total_found} 張（{format_size(report.total_bytes)}，A-Z 限定={report.alpha_only}）",
            f"實際搬移：{report.moved_files} 張｜目的已存在同檔去重移除來源：{report.dedup_removed_src} 張｜撞名改名：{report.already_exists_diff} 張",
            f"mv.db 對應：既有封面遷移 {report.db_linked_existing} 筆｜新入庫並遷移 {report.db_new_linked} 筆｜未對應作品 {report.moved_unlinked} 筆",
            f"錯誤數：{report.errors}",
        ],
    )
    return report
