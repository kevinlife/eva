"""分層影片去重引擎（L1 完全同檔 + L2 重複 _NNN 資料夾直接刪除；L3 報告；L4 分段保護）。

領域規則（專案 AGENTS.md）：
- 檔名含 _C（不分大小寫）通常代表中文字幕。
- 檔名含 _LTX（不分大小寫）代表清晰無碼，評分權重高於一般無碼。
- 預設 --apply 僅自動執行 L1 + L2 且直接刪除；L3 僅產出報告；L4 真分段嚴格保護。
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3
from typing import TYPE_CHECKING

from eva.core.db import connect_db, ensure_storage_roots, sync_location_fts, sync_video_fts
from eva.core.eva_writer import EvaWriter, now_utc8_str
from eva.core.file_ops import compute_quick_hash, compute_sha256, safe_move_file
from eva.core.normalizer import (
    choose_non_duplicate_relpath,
    classify_asset_type,
    detect_part_label,
    format_size,
    parse_filename_signals,
    score_video_quality,
)
from eva.services.scanner import is_alpha_top_dir, should_skip_dir, should_skip_file

if TYPE_CHECKING:
    from eva.core.logger import EvaLogger
    from eva.core.settings import EvaSettings

_MIN_L1_BYTES = 50 * 1024 * 1024  # 50 MB
_SUFFIX_DIR_RE = re.compile(r"^(.+)_(\d{2,3})$")


@dataclass
class DiskVideo:
    rel_path: str
    rel_dir: str
    filename: str
    full_path: Path
    size_bytes: int
    db_file_id: int | None
    db_video_id: int | None
    is_multipart: bool = False
    is_suffix_dir: bool = False


@dataclass
class L1Group:
    sha256: str
    size_bytes: int
    keep: DiskVideo
    remove: list[DiskVideo]


@dataclass
class L2MergePlan:
    dup_dir: str
    main_dir: str
    moves: list[tuple[str, str]]  # (src_rel, dst_rel)
    remove_dir: bool = True


@dataclass
class L3Group:
    code_key: str
    keep: DiskVideo
    others: list[DiskVideo]


@dataclass
class DedupReport:
    dry_run: bool
    mode: str
    levels: list[str]
    total_videos: int = 0
    l4_protected: int = 0
    l1_groups: list[L1Group] = field(default_factory=list)
    l2_plans: list[L2MergePlan] = field(default_factory=list)
    l3_groups: list[L3Group] = field(default_factory=list)
    deleted_files: int = 0
    quarantined_files: int = 0
    moved_files: int = 0
    removed_dirs: int = 0
    reclaimed_bytes: int = 0
    errors: int = 0


def _mark_multipart_files(videos_by_dir: dict[str, list[DiskVideo]]) -> int:
    """標記 L4 真分段影片（cd1/cd2、part1/2、A/B/D 及伴隨 A/B 出現的 C 段）。"""
    protected = 0
    for _, vids in videos_by_dir.items():
        part_letters_in_dir: set[str] = set()
        for v in vids:
            lbl = detect_part_label(Path(v.filename).stem)
            if lbl:
                v.is_multipart = True
                if lbl in ("A", "B", "D"):
                    part_letters_in_dir.add(lbl)
        # 若同目錄已存在 A 與 B 段，且另有以 C 結尾的檔案（如 AVOP-408C.mp4），亦保護為 C 段
        if {"A", "B"}.issubset(part_letters_in_dir):
            for v in vids:
                if v.is_multipart:
                    continue
                stem = Path(v.filename).stem
                if re.search(r"[A-Z]{2,6}-\d{2,5}[-_]?C$", stem, re.I) or re.match(r"^\d{5,8}C$", stem, re.I):
                    v.is_multipart = True
        for v in vids:
            if v.is_multipart:
                protected += 1
    return protected


def _keep_sort_key(v: DiskVideo) -> tuple:
    """排序保留優先序：非 _NNN 資料夾 > 已登記 DB > _LTX > 4K > 無碼 > _C > 封裝/大小 > 較短路徑。"""
    q = score_video_quality(v.filename, v.size_bytes)
    return (
        0 if v.is_suffix_dir else 1,
        1 if v.db_file_id is not None else 0,
        q,
        -len(v.rel_path),
    )


def _canonical_code_key(rel_dir: str) -> str:
    leaf = PurePosixPath(rel_dir).name.upper()
    m = _SUFFIX_DIR_RE.match(leaf)
    return m.group(1) if m else leaf


def run_dedup(
    settings: EvaSettings,
    logger: EvaLogger,
    *,
    dry_run: bool = True,
    mode: str = "delete",
    levels: tuple[str, ...] = ("L1", "L2"),
    include_l3: bool = False,
) -> DedupReport:
    """執行 AVS A-Z 分層影片去重檢核與處理。"""
    started_at = now_utc8_str()
    avs_root = settings.avs_root
    active_levels = list(dict.fromkeys([lv.upper() for lv in levels]))
    if include_l3 and "L3" not in active_levels:
        active_levels.append("L3")

    report = DedupReport(dry_run=dry_run, mode=mode, levels=active_levels)
    if not avs_root.is_dir():
        logger.error(f"去重根目錄不存在或未掛載：{avs_root}")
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
        jcd_root_id = root_rows["JCD_AVS"]

        db_by_rel: dict[str, tuple[int, int]] = {
            str(r["relative_path"]): (int(r["file_id"]), int(r["video_id"]))
            for r in conn.execute(
                "SELECT relative_path, file_id, video_id FROM media_files WHERE storage_root_id = ? AND status = 'present'",
                (jcd_root_id,),
            )
        }

        # 走訪磁碟收集影片與所有目錄檔案清單
        all_files_by_dir: dict[str, list[str]] = defaultdict(list)
        videos_by_dir: dict[str, list[DiskVideo]] = defaultdict(list)
        all_videos: list[DiskVideo] = []

        top_dirs = [
            e for e in sorted(os.listdir(avs_root))
            if (avs_root / e).is_dir()
            and not should_skip_dir(e)
            and (not settings.scan_alpha_only or is_alpha_top_dir(e))
        ]
        for top in top_dirs:
            for dirpath, dirnames, filenames in os.walk(avs_root / top):
                dirnames[:] = sorted(d for d in dirnames if not should_skip_dir(d))
                rel_dir = os.path.relpath(dirpath, avs_root).replace(os.sep, "/")
                leaf = PurePosixPath(rel_dir).name
                is_suf = bool(_SUFFIX_DIR_RE.match(leaf))
                for fn in sorted(filenames):
                    if should_skip_file(fn):
                        continue
                    rel = f"{rel_dir}/{fn}"
                    all_files_by_dir[rel_dir].append(rel)
                    if classify_asset_type(fn) != "video":
                        continue
                    full = Path(dirpath) / fn
                    try:
                        sz = full.stat().st_size
                    except OSError:
                        report.errors += 1
                        continue
                    db_info = db_by_rel.get(rel)
                    dv = DiskVideo(
                        rel_path=rel,
                        rel_dir=rel_dir,
                        filename=fn,
                        full_path=full,
                        size_bytes=sz,
                        db_file_id=db_info[0] if db_info else None,
                        db_video_id=db_info[1] if db_info else None,
                        is_suffix_dir=is_suf,
                    )
                    videos_by_dir[rel_dir].append(dv)
                    all_videos.append(dv)

        report.total_videos = len(all_videos)
        report.l4_protected = _mark_multipart_files(videos_by_dir)

        # ------------------------------------------------------------------
        # L1：完全同檔重複（size -> quick_hash -> 完整 SHA-256）
        # ------------------------------------------------------------------
        by_size: dict[int, list[DiskVideo]] = defaultdict(list)
        for v in all_videos:
            if v.size_bytes >= _MIN_L1_BYTES:
                by_size[v.size_bytes].append(v)

        l1_removed_rels: set[str] = set()
        for sz, grp in sorted(by_size.items()):
            if len(grp) < 2:
                continue
            by_qhash: dict[str, list[DiskVideo]] = defaultdict(list)
            for v in grp:
                try:
                    qh = compute_quick_hash(v.full_path)
                    by_qhash[qh].append(v)
                except OSError:
                    report.errors += 1
            for qh, qgrp in by_qhash.items():
                if len(qgrp) < 2:
                    continue
                by_sha: dict[str, list[DiskVideo]] = defaultdict(list)
                for v in qgrp:
                    try:
                        sha = compute_sha256(v.full_path)
                        by_sha[sha].append(v)
                    except OSError:
                        report.errors += 1
                for sha, sgrp in by_sha.items():
                    if len(sgrp) < 2:
                        continue
                    sgrp_sorted = sorted(sgrp, key=_keep_sort_key, reverse=True)
                    keep = sgrp_sorted[0]
                    rem = sgrp_sorted[1:]
                    report.l1_groups.append(L1Group(sha256=sha, size_bytes=sz, keep=keep, remove=rem))
                    for rv in rem:
                        l1_removed_rels.add(rv.rel_path)

        # ------------------------------------------------------------------
        # L2：同番號 _NNN 重複資料夾（整併回主資料夾，防撞命名）
        # ------------------------------------------------------------------
        all_dirs_set = set(all_files_by_dir.keys())
        for rel_dir in sorted(all_dirs_set):
            parent = str(PurePosixPath(rel_dir).parent)
            leaf = PurePosixPath(rel_dir).name
            m = _SUFFIX_DIR_RE.match(leaf)
            if not m:
                continue
            main_leaf = m.group(1)
            main_dir = f"{parent}/{main_leaf}" if parent != "." else main_leaf
            if main_dir not in all_dirs_set:
                continue
            existing_lower = {p.lower() for p in all_files_by_dir.get(main_dir, [])}
            moves: list[tuple[str, str]] = []
            for src_rel in sorted(all_files_by_dir.get(rel_dir, [])):
                if src_rel in l1_removed_rels and "L1" in active_levels:
                    continue
                fn = PurePosixPath(src_rel).name
                dst_rel = choose_non_duplicate_relpath(main_dir, fn, existing_lower)
                existing_lower.add(dst_rel.lower())
                moves.append((src_rel, dst_rel))
            report.l2_plans.append(L2MergePlan(dup_dir=rel_dir, main_dir=main_dir, moves=moves))

        # ------------------------------------------------------------------
        # L3：同片多版本（排除 L1 已移除與 L4 真分段，預設僅報告）
        # ------------------------------------------------------------------
        by_code_l3: dict[str, list[DiskVideo]] = defaultdict(list)
        for v in all_videos:
            if v.rel_path in l1_removed_rels:
                continue
            if v.is_multipart:
                continue
            key = _canonical_code_key(v.rel_dir)
            by_code_l3[key].append(v)

        for key, grp in sorted(by_code_l3.items()):
            if len(grp) < 2:
                continue
            ordered = sorted(grp, key=_keep_sort_key, reverse=True)
            report.l3_groups.append(L3Group(code_key=key, keep=ordered[0], others=ordered[1:]))

        # ------------------------------------------------------------------
        # 輸出報告與執行（dry_run=False 才動磁碟與 DB）
        # ------------------------------------------------------------------
        l1_reclaim_est = sum(rv.size_bytes for g in report.l1_groups for rv in g.remove)
        l1_file_cnt = sum(len(g.remove) for g in report.l1_groups)
        l2_move_cnt = sum(len(p.moves) for p in report.l2_plans)
        l3_file_cnt = sum(len(g.others) for g in report.l3_groups)

        if dry_run:
            for g in report.l1_groups[:15]:
                rem_list = ", ".join(r.rel_path for r in g.remove)
                logger.info(
                    f"[L1 重複] sha256={g.sha256[:12]} ({format_size(g.size_bytes)}) 保留 {g.keep.rel_path} ｜ 待刪 {rem_list}"
                )
            for p in report.l2_plans[:15]:
                logger.info(
                    f"[L2 整併] {p.dup_dir} -> {p.main_dir}（待搬移 {len(p.moves)} 檔）"
                )
            for g in report.l3_groups[:10]:
                k_sig = parse_filename_signals(g.keep.filename)
                o_desc = ", ".join(f"{o.filename}({format_size(o.size_bytes)})" for o in g.others)
                logger.skip(
                    f"[L3 僅報告] {g.code_key} 建議保留 {g.keep.filename}(LTX={k_sig.is_ltx},4K={k_sig.is_4k},C={k_sig.is_ch_sub},{format_size(g.keep.size_bytes)}) ｜ 其他：{o_desc}"
                )
        else:
            batch_id = f"dedup_{started_at.replace(':', '').replace('-', '').replace(' ', '_')}"
            writer = EvaWriter(conn=conn, auto_fts=False)
            touched_vids: set[int] = set()
            touched_locs: set[int] = set()
            q_root = settings.dedup_quarantine_dir

            def remove_one_file(dv: DiskVideo, reason_tag: str, kept_info: str) -> None:
                if not dv.full_path.exists():
                    return
                try:
                    if mode == "quarantine":
                        q_dst = q_root / dv.rel_path
                        safe_move_file(dv.full_path, q_dst)
                        report.quarantined_files += 1
                    else:
                        dv.full_path.unlink()
                        report.deleted_files += 1
                    report.reclaimed_bytes += dv.size_bytes
                    if dv.db_file_id is not None:
                        writer.record_file_deleted(
                            file_id=dv.db_file_id,
                            state="deleted",
                            action="delete",
                            batch_id=batch_id,
                            note=f"dedup:{reason_tag} mode={mode} {kept_info}",
                            ts=started_at,
                        )
                        if dv.db_video_id is not None:
                            touched_vids.add(dv.db_video_id)
                except Exception as exc:
                    report.errors += 1
                    logger.error(f"移除重複檔失敗 {dv.rel_path}：{exc}")

            if "L1" in active_levels:
                for g in report.l1_groups:
                    kept_ref = f"kept={g.keep.rel_path} sha256={g.sha256[:16]}"
                    for rv in g.remove:
                        remove_one_file(rv, "L1", kept_ref)

            if "L2" in active_levels:
                for plan in report.l2_plans:
                    for src_rel, dst_rel in plan.moves:
                        src_full = avs_root / src_rel
                        dst_full = avs_root / dst_rel
                        if not src_full.exists():
                            continue
                        try:
                            _, move_sha = safe_move_file(src_full, dst_full)
                            report.moved_files += 1
                            db_info = db_by_rel.get(src_rel)
                            if db_info is not None:
                                fid, vid = db_info
                                new_loc = writer.record_file_move(
                                    file_id=fid,
                                    new_root_id=jcd_root_id,
                                    new_rel_path=dst_rel,
                                    action="move",
                                    sha256=move_sha,
                                    batch_id=batch_id,
                                    evidence_source="eva_dedup",
                                    note=f"dedup:L2 整併 {plan.dup_dir} -> {plan.main_dir}",
                                    ts=started_at,
                                )
                                touched_vids.add(vid)
                                touched_locs.add(new_loc)
                        except Exception as exc:
                            report.errors += 1
                            logger.error(f"L2 搬移失敗 {src_rel} -> {dst_rel}：{exc}")

                    dup_full = avs_root / plan.dup_dir
                    if dup_full.is_dir():
                        try:
                            remaining = [x for x in os.listdir(dup_full) if not should_skip_file(x)]
                            if not remaining:
                                # 清掉殘留隱藏垃圾檔後移除空資料夾
                                for x in os.listdir(dup_full):
                                    xp = dup_full / x
                                    if xp.is_file():
                                        xp.unlink(missing_ok=True)
                                dup_full.rmdir()
                                report.removed_dirs += 1
                                frows = conn.execute(
                                    """
                                    SELECT DISTINCT video_id FROM physical_locations
                                    WHERE location_type='folder' AND storage_root_id=? AND relative_path=?
                                    """,
                                    (jcd_root_id, plan.dup_dir),
                                ).fetchall()
                                for fr in frows:
                                    writer.record_folder_deleted(
                                        video_id=int(fr["video_id"]),
                                        storage_root_id=jcd_root_id,
                                        relative_path=plan.dup_dir,
                                        batch_id=batch_id,
                                        note=f"dedup:L2 已整併至 {plan.main_dir}",
                                        ts=started_at,
                                    )
                        except OSError as exc:
                            logger.warning(f"無法移除目錄 {plan.dup_dir}：{exc}")

            if include_l3 and "L3" in active_levels:
                for g in report.l3_groups:
                    kept_ref = f"kept={g.keep.rel_path}"
                    for ov in g.others:
                        remove_one_file(ov, "L3", kept_ref)

            for vid in touched_vids:
                sync_video_fts(conn, vid)
            for lid in touched_locs:
                sync_location_fts(conn, lid)

            writer.record_ingestion_run(
                runner_type="eva_dedup",
                target=str(avs_root),
                started_at=started_at,
                status="completed",
                items_scanned=report.total_videos,
                items_added=0,
                items_updated=report.deleted_files + report.quarantined_files,
                items_moved=report.moved_files,
                error_count=report.errors,
                summary={
                    "mode": mode,
                    "levels": active_levels,
                    "l1_groups": len(report.l1_groups),
                    "l2_plans": len(report.l2_plans),
                    "l3_groups": len(report.l3_groups),
                    "l4_protected": report.l4_protected,
                    "deleted_files": report.deleted_files,
                    "quarantined_files": report.quarantined_files,
                    "moved_files": report.moved_files,
                    "removed_dirs": report.removed_dirs,
                    "reclaimed_bytes": report.reclaimed_bytes,
                },
            )
            conn.commit()
    finally:
        conn.close()

    tag = "預覽 (DRY-RUN)" if dry_run else f"已執行 ({mode})"
    details = [
        f"掃描影片總數：{report.total_videos}｜執行層級：{','.join(active_levels)}",
        f"L4 分段保護（跳過不刪）：{report.l4_protected} 檔",
        f"L1 完全同檔重複（SHA-256 驗證）：{len(report.l1_groups)} 組｜重複檔 {l1_file_cnt} 檔｜預估可釋放 {format_size(l1_reclaim_est)}",
        f"L2 重複 _NNN 資料夾：{len(report.l2_plans)} 個｜待整併搬移 {l2_move_cnt} 檔",
        f"L3 同片多版本（{'納入處理' if include_l3 else '僅報告不刪'}）：{len(report.l3_groups)} 組｜額外版本 {l3_file_cnt} 檔",
    ]
    if not dry_run:
        details.append(
            f"實際執行結果：刪除 {report.deleted_files} 檔｜隔離 {report.quarantined_files} 檔｜搬移 {report.moved_files} 檔｜移除空目錄 {report.removed_dirs} 個｜釋放 {format_size(report.reclaimed_bytes)}"
        )
    details.append(f"錯誤數：{report.errors}")
    logger.summary(f"AVS 影片去重報告 [{tag}]", details)
    return report
