"""多來源批次補完 Metadata 與封面服務（支援 Fallback 鏈、斷點續傳與鎖定保護）。

封面存放策略（專案 AGENTS.md — 冷熱分離）：
- 所有封面原圖統一存於本機長開之 EVA_COVERS（/vol1/1000/Share/AVS），絕不寫入 SPA。
- 目錄結構完全對齊 SPA AVS（如 A/ABF/ABF-129/ABF-129-cover.jpg）。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
import time
from typing import TYPE_CHECKING
from urllib.parse import urlparse

from eva.core.db import connect_db, ensure_storage_roots
from eva.core.eva_writer import EvaWriter, now_utc8_str
from eva.core.normalizer import compute_coded_target_dir, normalize_code
from eva.sources.common import (
    HttpClient,
    download_and_validate_cover,
    get_image_dimensions,
)
from eva.sources.fc2db import Fc2DbSource
from eva.sources.registry import build_enrich_sources

if TYPE_CHECKING:
    from eva.core.logger import EvaLogger
    from eva.core.settings import EvaSettings


@dataclass
class EnrichReport:
    dry_run: bool
    candidates: int = 0
    metadata_filled: int = 0
    covers_downloaded: int = 0
    cover_urls_saved: int = 0
    skipped_locked: int = 0
    not_found: int = 0
    errors: int = 0


def _guess_cover_ext(url: str) -> str:
    """依封面網址路徑推斷副檔名（預設 .jpg）。"""
    path_lower = urlparse(str(url or "")).path.lower()
    if path_lower.endswith(".webp"):
        return ".webp"
    if path_lower.endswith(".png"):
        return ".png"
    return ".jpg"


def _pick_cover_target(
    conn,
    settings: EvaSettings,
    root_ids: dict[str, int],
    video_id: int,
    canonical_code: str,
    ext: str = ".jpg",
) -> tuple[int, str, Path]:
    """決定封面落地路徑：一律寫入本機長開之 EVA_COVERS，並鏡像 SPA AVS 目錄結構。"""
    nas_row = conn.execute(
        """
        SELECT mf.relative_path
        FROM media_files mf
        JOIN storage_roots sr ON sr.root_id = mf.storage_root_id
        WHERE mf.video_id = ? AND mf.asset_type = 'video' AND mf.status = 'present'
          AND sr.root_code = 'JCD_AVS'
        ORDER BY mf.is_primary DESC, mf.file_id ASC
        LIMIT 1
        """,
        (video_id,),
    ).fetchone()
    if nas_row:
        parent_rel = str(PurePosixPath(str(nas_row["relative_path"])).parent)
        cover_rel = (
            f"{parent_rel}/{canonical_code}-cover{ext}"
            if parent_rel != "."
            else f"{canonical_code}-cover{ext}"
        )
    else:
        target_dir = compute_coded_target_dir(canonical_code)
        cover_rel = f"{target_dir}/{canonical_code}-cover{ext}"

    abs_path = settings.cover_dir / cover_rel
    return root_ids["EVA_COVERS"], cover_rel, abs_path


def run_enrich(
    settings: EvaSettings,
    logger: EvaLogger,
    *,
    want_metadata: bool = True,
    want_cover: bool = True,
    only_missing_any: bool = False,
    upgrade_small_covers: bool = False,
    min_cover_width: int = 400,
    min_cover_bytes: int = 25000,
    code: str | None = None,
    limit: int | None = None,
    source_names: list[str] | None = None,
    dry_run: bool = False,
) -> EnrichReport:
    """批次透過多來源 Fallback 鏈補齊缺漏的 Metadata 與封面。"""
    started_at = now_utc8_str()
    report = EnrichReport(dry_run=dry_run)
    sources = build_enrich_sources(settings, logger, names=source_names)
    if not sources:
        logger.error("沒有可用的 Metadata 來源，請檢查 EVA_ENRICH_SOURCES 設定。")
        report.errors += 1
        return report

    conn = connect_db(settings.db_path, busy_timeout_ms=settings.busy_timeout_ms, read_only=dry_run)
    dl_client = HttpClient(
        timeout=settings.http_timeout_sec,
        delay_sec=max(0.2, settings.request_delay_sec),
        proxy=settings.http_proxy,
        retries=1,
    )

    try:
        if dry_run:
            root_ids = {
                str(r["root_code"]): int(r["root_id"])
                for r in conn.execute("SELECT root_code, root_id FROM storage_roots")
            }
        else:
            root_ids = ensure_storage_roots(conn, settings)
            conn.commit()

        where = ["v.code_status = 'coded'", "v.merged_into_video_id IS NULL"]
        params: list = []
        if code:
            canon = normalize_code(code)
            where.append("v.canonical_code = ?")
            params.append(canon)
        else:
            conds = []
            if want_metadata:
                if only_missing_any:
                    conds.append(
                        "(v.title IS NULL OR TRIM(v.title)='' OR v.release_date IS NULL OR TRIM(v.release_date)='' OR v.maker IS NULL OR TRIM(v.maker)='' OR NOT EXISTS (SELECT 1 FROM video_actors va WHERE va.video_id=v.video_id))"
                    )
                else:
                    conds.append("(v.title IS NULL OR TRIM(v.title)='')")
            if want_cover:
                if upgrade_small_covers:
                    conds.append(
                        """(
                            NOT EXISTS (
                                SELECT 1 FROM media_files mf
                                WHERE mf.video_id=v.video_id AND mf.asset_type IN ('cover','fanart') AND mf.status='present'
                            )
                            OR EXISTS (
                                SELECT 1 FROM media_files mf
                                WHERE mf.video_id=v.video_id AND mf.asset_type IN ('cover','fanart') AND mf.status='present'
                                  AND COALESCE(mf.size_bytes, 0) < 50000
                            )
                        )"""
                    )
                else:
                    conds.append(
                        "NOT EXISTS (SELECT 1 FROM media_files mf WHERE mf.video_id=v.video_id AND mf.asset_type IN ('cover','fanart') AND mf.status='present')"
                    )
            if conds:
                where.append("(" + " OR ".join(conds) + ")")

        sql = f"""
            SELECT v.video_id, v.canonical_code, v.title, v.is_metadata_locked,
                   EXISTS (SELECT 1 FROM media_files mf WHERE mf.video_id=v.video_id AND mf.asset_type IN ('cover','fanart') AND mf.status='present') AS has_cover
            FROM videos v
            WHERE {' AND '.join(where)}
            ORDER BY v.video_id ASC
        """
        if limit is not None and limit > 0:
            sql += f" LIMIT {int(limit)}"
        rows = conn.execute(sql, params).fetchall()

        # 若啟用 upgrade_small_covers 且指定單一番號或掃出磁碟上未入庫的小 *-cover.jpg，補充偵測
        if upgrade_small_covers:
            filtered = []
            for row in rows:
                vid_i = int(row["video_id"])
                canon_i = str(row["canonical_code"])
                if not row["has_cover"] or code:
                    filtered.append(row)
                    continue
                small_row = conn.execute(
                    """
                    SELECT sr.nas_linux_path, mf.relative_path, mf.size_bytes
                    FROM media_files mf
                    JOIN storage_roots sr ON sr.root_id = mf.storage_root_id
                    WHERE mf.video_id=? AND mf.asset_type IN ('cover','fanart') AND mf.status='present'
                    ORDER BY mf.is_primary DESC, COALESCE(mf.size_bytes, 0) DESC
                    LIMIT 1
                    """,
                    (vid_i,),
                ).fetchone()
                if small_row is None:
                    filtered.append(row)
                    continue
                p_cov = Path(str(small_row["nas_linux_path"])) / str(small_row["relative_path"])
                sz_cov = int(small_row["size_bytes"] or 0)
                if sz_cov < 50000:
                    if p_cov.is_file():
                        dims = get_image_dimensions(p_cov.read_bytes())
                        if dims is None or dims[0] < min_cover_width:
                            filtered.append(row)
                    else:
                        filtered.append(row)
            rows = filtered

        report.candidates = len(rows)

        if not rows:
            logger.info("找不到需要補完的影片。")
            return report

        logger.info(
            f"開始補完 {len(rows)} 部影片（來源鏈：{','.join(s.source_name for s in sources)}｜metadata={want_metadata}｜cover={want_cover}｜dry_run={dry_run}）"
        )
        writer = None if dry_run else EvaWriter(conn=conn, auto_fts=True)
        collected_series: list[str] = []

        for idx, row in enumerate(rows, start=1):
            vid = int(row["video_id"])
            canon = str(row["canonical_code"])
            locked = bool(row["is_metadata_locked"])
            has_cover = bool(row["has_cover"])
            missing_title = not str(row["title"] or "").strip()

            found_any = False
            best_cover_url: str | None = None
            best_cover_referer: str | None = None
            merged_meta_fields: dict[str, str | None] = {}

            # FC2 開頭番號自動優先使用 fc2db（fc2cmadb + FC2 官方），再退回原來源鏈
            code_sources = sources
            if canon.upper().startswith("FC2") and all(s.source_name != "fc2db" for s in sources):
                code_sources = [Fc2DbSource(settings, logger)] + sources

            for src in code_sources:
                try:
                    res = src.fetch_by_code(canon, fetch_magnets=(src.source_name == "jav_pilot"))
                except Exception as exc:
                    logger.warning(f"[{idx}/{len(rows)}] {canon} 來源 {src.source_name} 錯誤：{exc}")
                    report.errors += 1
                    continue
                if res is None:
                    continue
                m = res.metadata
                found_any = True
                if m.cover_url and not best_cover_url:
                    best_cover_url = m.cover_url
                    best_cover_referer = m.source_url
                if m.title and not merged_meta_fields.get("title"):
                    merged_meta_fields["title"] = m.title
                if m.release_date and not merged_meta_fields.get("release_date"):
                    merged_meta_fields["release_date"] = m.release_date
                if m.director and not merged_meta_fields.get("director"):
                    merged_meta_fields["director"] = m.director
                if m.maker and not merged_meta_fields.get("maker"):
                    merged_meta_fields["maker"] = m.maker
                if m.series and not merged_meta_fields.get("series"):
                    merged_meta_fields["series"] = m.series
                if m.series and not dry_run:
                    collected_series.append(str(m.series))

                if not dry_run and writer is not None:
                    writer.upsert_video_source(
                        vid,
                        m.source,
                        source_url=m.source_url,
                        rating=m.rating,
                        votes=m.votes,
                        title=m.title,
                        release_date=m.release_date,
                        cover_url=m.cover_url,
                        query_note=m.query_note,
                    )
                    if m.cover_url:
                        report.cover_urls_saved += 1
                    if not locked and want_metadata:
                        writer.find_or_create_coded_video(
                            canon,
                            title=m.title,
                            original_title=m.original_title,
                            release_date=m.release_date,
                            director=m.director,
                            maker=m.maker,
                            series=m.series,
                            metadata_source=m.source,
                        )
                        if m.actors:
                            writer.upsert_actors(vid, m.actors)
                    if res.magnets:
                        writer.upsert_magnets(vid, m.source, [pm.to_dict() for pm in res.magnets])
                    conn.commit()
                else:
                    if m.cover_url:
                        report.cover_urls_saved += 1

                # 若已取得片名、導演/片商與封面，無須再查詢下一個備援來源
                if merged_meta_fields.get("title") and merged_meta_fields.get("maker") and best_cover_url:
                    break

            if not found_any:
                report.not_found += 1
                logger.skip(f"[{idx}/{len(rows)}] {canon} 各來源均查無資料")
                continue

            if locked and want_metadata:
                report.skipped_locked += 1
                logger.skip(f"[{idx}/{len(rows)}] {canon} 主表已鎖定，僅更新來源與封面網址")
            elif want_metadata and (missing_title or only_missing_any) and merged_meta_fields.get("title"):
                report.metadata_filled += 1
                logger.ok(
                    f"[{idx}/{len(rows)}] {canon} 取得 Metadata：{merged_meta_fields.get('title', '')[:40]}｜發行日={merged_meta_fields.get('release_date') or '-'}｜片商={merged_meta_fields.get('maker') or '-'}"
                )

            # 封面落地處理（支援重抓低解析度小封面）
            need_cover_dl = want_cover and bool(best_cover_url) and (not has_cover or upgrade_small_covers)
            cover_ext = _guess_cover_ext(best_cover_url) if best_cover_url else ".jpg"
            if need_cover_dl and upgrade_small_covers and has_cover:
                _, rel_chk, abs_chk = _pick_cover_target(conn, settings, root_ids, vid, canon, cover_ext)
                if abs_chk.is_file():
                    ex_data = abs_chk.read_bytes()
                    ex_dims = get_image_dimensions(ex_data)
                    if len(ex_data) >= 50000 and ex_dims is not None and ex_dims[0] >= min_cover_width:
                        need_cover_dl = False
                        logger.skip(
                            f"[{idx}/{len(rows)}] {canon} 既有封面已達高解析度（{ex_dims[0]}x{ex_dims[1]}, {len(ex_data)} bytes），略過重抓"
                        )

            if need_cover_dl:
                assert best_cover_url is not None
                if dry_run:
                    if "EVA_COVERS" in root_ids:
                        root_id_preview, rel_preview, abs_preview = _pick_cover_target(
                            conn, settings, root_ids, vid, canon, cover_ext
                        )
                        logger.info(f"[預覽封面] {canon} -> {abs_preview}（來源：{best_cover_url}）")
                    else:
                        logger.info(f"[預覽封面] {canon} 來源網址：{best_cover_url}")
                else:
                    assert writer is not None
                    root_id_dst, rel_dst, abs_dst = _pick_cover_target(
                        conn, settings, root_ids, vid, canon, cover_ext
                    )
                    ok, sz, info = download_and_validate_cover(
                        dl_client,
                        best_cover_url,
                        abs_dst,
                        referer=best_cover_referer,
                        min_bytes=min_cover_bytes,
                        min_width=min_cover_width,
                    )
                    if ok:
                        st = abs_dst.stat()
                        writer.upsert_media_file_and_location(
                            video_id=vid,
                            storage_root_id=root_id_dst,
                            relative_path=rel_dst,
                            size_bytes=sz,
                            mtime_ns=st.st_mtime_ns,
                            inode=st.st_ino,
                            dev_id=st.st_dev,
                            asset_type="cover",
                            is_primary=1,
                            evidence_source="eva_enrich",
                        )
                        conn.commit()
                        report.covers_downloaded += 1
                        logger.ok(f"[{idx}/{len(rows)}] {canon} 封面已儲存：{abs_dst}（{sz} bytes, {info}）")
                    else:
                        report.errors += 1
                        logger.warning(f"[{idx}/{len(rows)}] {canon} 封面下載失敗：{info}")

            if idx < len(rows) and settings.request_delay_sec > 0:
                time.sleep(settings.request_delay_sec)

        if not dry_run and writer is not None:
            writer.record_ingestion_run(
                runner_type="eva_enrich",
                target=",".join(s.source_name for s in sources),
                started_at=started_at,
                status="completed",
                items_scanned=report.candidates,
                items_added=report.covers_downloaded,
                items_updated=report.metadata_filled,
                items_moved=0,
                error_count=report.errors,
                summary={
                    "metadata_filled": report.metadata_filled,
                    "covers_downloaded": report.covers_downloaded,
                    "cover_urls_saved": report.cover_urls_saved,
                    "skipped_locked": report.skipped_locked,
                    "not_found": report.not_found,
                },
            )
            conn.commit()
    finally:
        conn.close()
        for src in sources:
            logout_fn = getattr(src, "logout", None)
            if callable(logout_fn):
                logout_fn()

    if not dry_run and settings.auto_translate_series and collected_series:
        try:
            from eva.services.translator import translate_missing_series

            translate_missing_series(
                settings.db_path,
                candidate_names=collected_series,
                busy_timeout_ms=settings.busy_timeout_ms,
                timeout=min(15.0, float(settings.http_timeout_sec)),
                proxy=settings.http_proxy,
                logger=logger,
            )
        except Exception as exc:
            logger.warning(f"enrich 自動補翻系列失敗（已略過）：{type(exc).__name__}: {exc}")

    tag = "預覽 (DRY-RUN)" if dry_run else "已寫入 mv.db"
    logger.summary(
        f"Metadata / 封面補完完成 [{tag}]",
        [
            f"候選影片：{report.candidates}",
            f"Metadata 補齊：{report.metadata_filled}｜鎖定跳過：{report.skipped_locked}｜查無資料：{report.not_found}",
            f"封面網址寫入：{report.cover_urls_saved}｜封面原圖下載：{report.covers_downloaded}",
            f"錯誤數：{report.errors}",
        ],
    )
    return report
