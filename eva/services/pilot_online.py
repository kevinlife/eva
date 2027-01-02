"""系統維運「線上查詢」（JAV-Pilot）即時查詢、防盜鏈封面代理與背景寫入 DB 服務。

設計重點（遵循 AGENTS.md）：
- 僅供非唯讀模式使用（呼叫端與 API 層均強制檢查 readonly）。
- 支援兩種查詢模式：
  1. code（番號）：單筆或多筆（最多 20 筆），即時取完整 Metadata＋磁力（FC2 自動切 javdb+fc2+fc2db）。
  2. actor（演員）：快速列表探索（fetch_magnets=False），僅對勾選要寫入 DB 的作品逐筆補抓磁力。
- 查詢結果自動比對 mv.db（含 video_code_aliases）標註 new / in_db / in_stock。
- 寫入 DB 採輕量背景進度輪詢（單筆／多筆皆不逾時），嚴格保護 is_metadata_locked = 1，
  選配同步下載封面至 EVA_COVERS 並預建 WebP 縮圖，完成後寫入 ingestion_runs 稽核紀錄。
"""

from __future__ import annotations

from collections import OrderedDict
import ipaddress
import mimetypes
from pathlib import Path, PurePosixPath
import re
import socket
import sqlite3
import threading
import time
from typing import Any, Callable
from urllib.parse import urlparse
import uuid

from eva.core.db import connect_db, ensure_storage_roots
from eva.core.eva_writer import EvaWriter, now_utc8_str
from eva.core.file_ops import compute_quick_hash
from eva.core.logger import EvaLogger
from eva.core.normalizer import (
    choose_non_duplicate_relpath,
    clean_actors,
    compact_alias_key,
    compute_coded_target_dir,
    normalize_code,
    split_actors_str,
)
from eva.core.settings import EvaSettings
from eva.services.thumbs import (
    DEFAULT_THUMB_WIDTHS,
    build_thumb_cache_path,
    generate_webp_thumb,
    pillow_available,
)
from eva.sources.common import (
    HttpClient,
    download_and_validate_cover,
    is_valid_image_bytes,
    upgrade_cover_url,
)
from eva.sources.jav_pilot import JavPilotSource, build_enrich_result

_MAX_CODE_BATCH = 20
_MAX_IMPORT_BATCH = 100
_MAX_PROXY_BYTES = 6 * 1024 * 1024
_CODE_SPLIT_RE = re.compile(r"[\s,，;；]+")


def _parse_code_list(raw_query: str) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for tok in _CODE_SPLIT_RE.split(str(raw_query or "").strip()):
        c = tok.strip().upper()
        if not c:
            continue
        norm = normalize_code(c) or c
        if norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


def _annotate_db_status(conn: sqlite3.Connection, items: list[dict[str, Any]]) -> None:
    """批次比對 mv.db（含 video_code_aliases），為每筆線上查詢結果標註 DB 與 NAS 在庫狀態。"""
    if not items:
        return

    canon_list = sorted({str(it["canonical_code"]).upper() for it in items if it.get("canonical_code")})
    compact_list = sorted({compact_alias_key(c).upper() for c in canon_list if compact_alias_key(c)})

    code_to_vid: dict[str, int] = {}
    if canon_list:
        ph = ",".join("?" for _ in canon_list)
        for r in conn.execute(
            f"SELECT video_id, UPPER(canonical_code) AS cc FROM videos WHERE merged_into_video_id IS NULL AND UPPER(canonical_code) IN ({ph})",
            canon_list,
        ).fetchall():
            code_to_vid[str(r["cc"])] = int(r["video_id"])

    compact_to_vid: dict[str, int] = {}
    if compact_list:
        ph = ",".join("?" for _ in compact_list)
        for r in conn.execute(
            f"""
            SELECT a.normalized_alias, COALESCE(v.merged_into_video_id, v.video_id) AS vid
            FROM video_code_aliases a
            JOIN videos v ON v.video_id = a.video_id
            WHERE a.normalized_alias IN ({ph})
            """,
            compact_list,
        ).fetchall():
            compact_to_vid[str(r["normalized_alias"]).upper()] = int(r["vid"])

    matched_vids: set[int] = set()
    for it in items:
        cc = str(it.get("canonical_code") or "").upper()
        ck = compact_alias_key(cc).upper()
        vid = code_to_vid.get(cc) or compact_to_vid.get(ck)
        if vid is not None:
            matched_vids.add(vid)
            it["existing_video_id"] = vid
        else:
            it["existing_video_id"] = None

    stats_by_vid: dict[int, dict[str, Any]] = {}
    if matched_vids:
        vlist = sorted(matched_vids)
        ph = ",".join("?" for _ in vlist)
        for r in conn.execute(
            f"""
            SELECT
                v.video_id,
                v.is_metadata_locked,
                (SELECT COUNT(*) FROM media_files m WHERE m.video_id = v.video_id AND m.asset_type = 'video' AND m.status = 'present') AS nas_cnt,
                (SELECT COUNT(*) FROM media_files m WHERE m.video_id = v.video_id AND m.asset_type IN ('cover', 'fanart') AND m.status = 'present') AS cov_cnt,
                (SELECT COUNT(*) FROM magnets mg WHERE mg.video_id = v.video_id) AS mag_cnt
            FROM videos v
            WHERE v.video_id IN ({ph})
            """,
            vlist,
        ).fetchall():
            stats_by_vid[int(r["video_id"])] = {
                "is_locked": bool(r["is_metadata_locked"]),
                "nas_cnt": int(r["nas_cnt"] or 0),
                "cov_cnt": int(r["cov_cnt"] or 0),
                "mag_cnt": int(r["mag_cnt"] or 0),
            }

    for it in items:
        vid = it.get("existing_video_id")
        if vid is None or vid not in stats_by_vid:
            it["db_status"] = "new"
            it["existing_magnet_count"] = 0
            it["existing_has_cover"] = False
            it["existing_is_locked"] = False
        else:
            st = stats_by_vid[vid]
            it["db_status"] = "in_stock" if st["nas_cnt"] > 0 else "in_db"
            it["existing_magnet_count"] = st["mag_cnt"]
            it["existing_has_cover"] = st["cov_cnt"] > 0
            it["existing_is_locked"] = st["is_locked"]


def search_pilot_online(
    conn: sqlite3.Connection,
    settings: EvaSettings,
    *,
    mode: str,
    query: str,
    limit: int = 30,
    source_factory: Callable[[EvaSettings], Any] | None = None,
) -> dict[str, Any]:
    """即時透過 JAV-Pilot 查詢番號（含磁力）、演員作品清單或 Top New / Top Hot 榜單（快速預覽），並比對 mv.db。"""
    t0 = time.perf_counter()
    clean_mode = str(mode or "code").strip().lower()
    if clean_mode not in ("code", "actor", "topnew", "tophot"):
        raise ValueError(f"不支援的線上查詢模式：{mode}（僅支援 code / actor / topnew / tophot）")
    clean_query = str(query or "").strip()
    if clean_mode in ("code", "actor") and not clean_query:
        raise ValueError("請輸入要查詢的番號或演員名稱")
    default_lim = 10 if clean_mode in ("topnew", "tophot") else 30
    limit = max(1, min(int(limit or default_lim), 100))

    factory = source_factory or (lambda cfg: JavPilotSource(cfg))
    items: list[dict[str, Any]] = []
    errors: list[str] = []

    with factory(settings) as src:
        if clean_mode == "code":
            codes = _parse_code_list(clean_query)
            if not codes:
                raise ValueError("未解析出有效的番號")
            if len(codes) > _MAX_CODE_BATCH:
                raise ValueError(f"單次最多查詢 {_MAX_CODE_BATCH} 個番號（目前 {len(codes)} 個）")

            for code in codes:
                try:
                    er = src.fetch_by_code(code, fetch_magnets=True)
                except Exception as exc:
                    errors.append(f"{code}：{type(exc).__name__}: {exc}")
                    continue
                if er is None:
                    errors.append(f"{code}：查無資料")
                    continue
                m = er.metadata
                canon = normalize_code(m.raw_code or code)
                mags = er.magnets or []
                items.append(
                    {
                        "canonical_code": canon,
                        "raw_code": m.raw_code or code,
                        "title": m.title or canon,
                        "original_title": m.original_title,
                        "release_date": m.release_date,
                        "actors": list(m.actors or []),
                        "director": m.director,
                        "maker": m.maker,
                        "series": m.series,
                        "rating": m.rating,
                        "votes": m.votes,
                        "cover_url": upgrade_cover_url(m.cover_url) if m.cover_url else None,
                        "source_url": m.source_url,
                        "source": m.source or "javbus",
                        "query_note": f"(Online: {canon})",
                        "magnets_loaded": True,
                        "magnet_count": len(mags),
                        "has_ltx": any(pm.is_ltx == 1 for pm in mags),
                        "has_4k": any(pm.is_4k == 1 for pm in mags),
                        "has_ch_sub": any(pm.has_ch_sub == 1 for pm in mags),
                        "has_uncensored": any(pm.is_uncensored == 1 for pm in mags),
                        "magnets": [pm.to_dict() for pm in mags],
                    }
                )
        elif clean_mode in ("topnew", "tophot"):
            if clean_mode == "topnew":
                boards = [
                    ("javdb", "board=javdb&period=daily&category=censored", f"(TopNew {limit}, 有碼日榜)"),
                    ("FANZA", "board=fanza&period=daily&category=AV", f"(TopNew {limit}, AV日榜)"),
                ]
            else:
                boards = [
                    ("javdb", "board=javdb&period=weekly&category=censored", f"(Top {limit}, 有碼週榜)"),
                    ("FANZA", "board=fanza&period=realtime&category=AV", f"(Top {limit}, AV實時榜)"),
                ]
            seen_canon: set[str] = set()
            for source_name, qs, note in boards:
                try:
                    rank = src._call(f"/api/rankings?{qs}")
                except Exception as exc:
                    errors.append(f"{source_name} 榜單失敗：{type(exc).__name__}: {exc}")
                    continue
                raw_items = list(rank.get("items") or [])
                if clean_mode == "topnew":
                    dedup: dict[str, dict[str, Any]] = {}
                    for it in raw_items:
                        ck = str(it.get("code") or "").strip().upper()
                        if ck and ck not in dedup:
                            dedup[ck] = it
                    board_items = sorted(
                        dedup.values(),
                        key=lambda x: (str(x.get("release_date") or ""), int(x.get("votes") or 0)),
                        reverse=True,
                    )[:limit]
                else:
                    board_items = raw_items[:limit]

                for it in board_items:
                    raw_code = str(it.get("code") or "").strip()
                    if not raw_code:
                        continue
                    canon = normalize_code(raw_code)
                    if canon in seen_canon:
                        continue
                    seen_canon.add(canon)
                    cov_raw = it.get("cover")
                    cov_url = (
                        upgrade_cover_url(str(cov_raw.get("url")))
                        if isinstance(cov_raw, dict) and cov_raw.get("url")
                        else (upgrade_cover_url(str(cov_raw)) if isinstance(cov_raw, str) and cov_raw.strip() else None)
                    )
                    actors = split_actors_str(str(it.get("subtitle") or ""))
                    items.append(
                        {
                            "canonical_code": canon,
                            "raw_code": raw_code,
                            "title": str(it.get("title") or canon).strip(),
                            "original_title": None,
                            "release_date": str(it.get("release_date") or "").strip() or None,
                            "actors": actors,
                            "director": None,
                            "maker": None,
                            "series": None,
                            "rating": float(it["rating"]) if it.get("rating") not in (None, "", "-") else None,
                            "votes": int(it["votes"]) if it.get("votes") not in (None, "", "-") else None,
                            "cover_url": cov_url,
                            "source_url": str(it.get("detail_url") or "").strip() or None,
                            "source": source_name,
                            "query_note": note,
                            "magnets_loaded": False,
                            "magnet_count": 0,
                            "has_ltx": False,
                            "has_4k": False,
                            "has_ch_sub": False,
                            "has_uncensored": False,
                            "magnets": [],
                        }
                    )
        else:
            # 演員快速探索：fetch_magnets=False 先呈現作品清單供勾選，寫入時才補抓磁力
            discovered: dict[str, dict[str, Any]] = {}
            cont: str | None = None
            max_hops = max(1, (limit + 29) // 30)
            req_limit = min(limit, 30)
            for _ in range(max_hops):
                sr = src._run_search(
                    clean_query,
                    sources=["javbus"],
                    search_kind="actor",
                    match="auto",
                    sort="release_date_desc",
                    result_limit=req_limit,
                    fetch_magnets=False,
                    continuation_token=cont,
                )
                if sr.get("error"):
                    errors.append(str(sr["error"]))
                    break
                prev_cnt = len(discovered)
                for rr in (sr.get("results") or []):
                    ck = str(rr.get("canonical_code") or rr.get("code") or "").strip().upper()
                    if ck and ck not in discovered:
                        discovered[ck] = rr
                added = len(discovered) - prev_cnt
                cont = sr.get("continuation_token")
                if len(discovered) >= limit or not sr.get("can_continue") or not cont or added == 0:
                    break
                req_limit = min(limit, len(discovered) + 30)

            ordered = sorted(
                discovered.values(),
                key=lambda x: (str(x.get("release_date") or ""), str(x.get("code") or "")),
                reverse=True,
            )[:limit]
            for meta_raw in ordered:
                raw_code = str(meta_raw.get("code") or meta_raw.get("canonical_code") or "").strip()
                if not raw_code:
                    continue
                canon = normalize_code(raw_code)
                er = build_enrich_result(
                    "javbus",
                    raw_code,
                    [meta_raw],
                    query_note=f"(Actor: {clean_query})",
                    ranking_item=meta_raw,
                )
                m = er.metadata
                actors = list(m.actors or []) or [clean_query]
                items.append(
                    {
                        "canonical_code": canon,
                        "raw_code": raw_code,
                        "title": m.title or canon,
                        "original_title": m.original_title,
                        "release_date": m.release_date,
                        "actors": actors,
                        "director": m.director,
                        "maker": m.maker,
                        "series": m.series,
                        "rating": m.rating,
                        "votes": m.votes,
                        "cover_url": upgrade_cover_url(m.cover_url) if m.cover_url else None,
                        "source_url": m.source_url,
                        "source": m.source or "javbus",
                        "query_note": f"(Actor: {clean_query})",
                        "magnets_loaded": False,
                        "magnet_count": 0,
                        "has_ltx": False,
                        "has_4k": False,
                        "has_ch_sub": False,
                        "has_uncensored": False,
                        "magnets": [],
                    }
                )

    _annotate_db_status(conn, items)
    return {
        "mode": clean_mode,
        "query": clean_query,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "total": len(items),
        "errors": errors,
        "items": items,
    }


def _validate_public_http_url(url: str, *, resolve_dns: bool = True) -> str:
    """驗證預覽代理與封面下載目標網址為公開 http/https 位址，阻擋 SSRF（loopback / 私有 / link-local IP）。"""
    raw = str(url or "").strip()
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("不支援的圖片網址協定")

    host = parsed.hostname.strip().lower()
    if host in ("localhost", "localhost.localdomain"):
        raise ValueError("禁止存取本機內部網址")

    try:
        ip_obj = ipaddress.ip_address(host)
        if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved or ip_obj.is_multicast:
            raise ValueError("禁止存取內部網路位址")
    except ValueError as exc:
        if "禁止存取" in str(exc):
            raise
        if resolve_dns:
            # 網域名稱：解析後檢查所有 IP
            try:
                infos = socket.getaddrinfo(host, None)
            except socket.gaierror as gexc:
                raise ValueError(f"無法解析圖片主機：{host}") from gexc
            for info in infos:
                ip_str = info[4][0]
                try:
                    ip_obj = ipaddress.ip_address(ip_str)
                except ValueError:
                    continue
                if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved or ip_obj.is_multicast:
                    raise ValueError("禁止存取內部網路位址")
    return raw


def fill_video_cover_from_url(
    settings: EvaSettings,
    *,
    video_id: int,
    cover_url: str,
    cover_downloader: Callable[[HttpClient, str, Path], tuple[bool, int, str]] | None = None,
) -> dict[str, Any]:
    """為缺少本機封面的作品即時下載並登記封面至 EVA_COVERS，並預建 WebP 縮圖。

    設計原則：
    - 嚴格遵守冷熱分離（僅寫入 EVA_COVERS，不寫入 JCD_AVS / JCD_FC2）。
    - 若作品已有現役本機封面（present cover/fanart），直接略過不覆蓋。
    - 僅寫入 media_files / physical_locations，不修改 videos 主表 metadata（亦不受 is_metadata_locked 阻擋）。
    """
    raw_url = str(cover_url or "").strip()
    if not raw_url:
        raise ValueError("缺少有效的封面網址")

    # 先做協定與文字型 IP 的 SSRF 檢查（無需 DNS），再確認作品存在與否
    safe_url = _validate_public_http_url(raw_url, resolve_dns=False)
    up_url = upgrade_cover_url(safe_url)
    up_url = _validate_public_http_url(up_url, resolve_dns=False)

    resolve_dns = cover_downloader is None

    conn = connect_db(settings.db_path, busy_timeout_ms=settings.busy_timeout_ms, read_only=False)
    try:
        vrow = conn.execute(
            "SELECT video_id, canonical_code, code_status FROM videos WHERE video_id = ? AND merged_into_video_id IS NULL",
            (int(video_id),),
        ).fetchone()
        if not vrow:
            raise LookupError("找不到指定的作品")

        existing_cov = conn.execute(
            """
            SELECT file_id, relative_path FROM media_files
            WHERE video_id = ? AND asset_type IN ('cover', 'fanart') AND status = 'present'
            LIMIT 1
            """,
            (int(video_id),),
        ).fetchone()
        if existing_cov:
            return {
                "ok": True,
                "video_id": int(video_id),
                "downloaded": False,
                "skipped": True,
                "reason": "作品已有本機封面",
                "file_id": int(existing_cov["file_id"]),
                "relative_path": str(existing_cov["relative_path"]),
            }

        # 真正要發出外部請求前執行完整 DNS SSRF 驗證
        if resolve_dns:
            up_url = _validate_public_http_url(up_url, resolve_dns=True)

        root_ids = ensure_storage_roots(conn, settings)
        cover_root_id = root_ids.get("EVA_COVERS")
        if cover_root_id is None:
            raise RuntimeError("找不到 EVA_COVERS 儲存池設定")

        raw_canon = str(vrow["canonical_code"] or "").strip()
        canon = (normalize_code(raw_canon) or raw_canon) if raw_canon else ""
        ext = PurePosixPath(up_url.split("?", 1)[0]).suffix.lower()
        if ext not in (".jpg", ".jpeg", ".png", ".webp"):
            ext = ".jpg"

        if canon:
            cov_dir_rel = compute_coded_target_dir(canon)
            filename = f"{canon}-cover{ext}"
        else:
            cov_dir_rel = f"!/{int(video_id)}"
            filename = f"video-{int(video_id)}-cover{ext}"

        existing_cov_rels = {
            str(r["relative_path"]).lower()
            for r in conn.execute(
                "SELECT relative_path FROM media_files WHERE storage_root_id = ? AND status = 'present'",
                (cover_root_id,),
            ).fetchall()
        }
        cov_rel = choose_non_duplicate_relpath(cov_dir_rel, filename, existing_cov_rels)
        cov_abs = settings.cover_dir / cov_rel

        dl_fn = cover_downloader or download_and_validate_cover
        http_client = HttpClient(
            proxy=settings.http_proxy or None,
            timeout=settings.http_timeout_sec,
            delay_sec=0.0,
            retries=1,
        )
        ok, _, info_msg = dl_fn(http_client, up_url, cov_abs)
        if not ok or not cov_abs.is_file():
            raise RuntimeError(f"封面下載失敗：{info_msg}")

        st = cov_abs.stat()
        with EvaWriter(conn=conn, auto_fts=False) as writer:
            file_id, _ = writer.upsert_media_file_and_location(
                video_id=int(video_id),
                storage_root_id=cover_root_id,
                relative_path=cov_rel,
                size_bytes=int(st.st_size),
                mtime_ns=int(st.st_mtime_ns),
                inode=int(st.st_ino),
                dev_id=int(st.st_dev),
                quick_hash=compute_quick_hash(cov_abs),
                asset_type="cover",
                is_primary=1,
                evidence_source="web_metadata_fill",
                origin_tag="jav_pilot_lookup",
                ts=now_utc8_str(),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    if pillow_available():
        for w in DEFAULT_THUMB_WIDTHS:
            try:
                cf = build_thumb_cache_path(settings.thumb_cache_dir, cov_rel, w)
                generate_webp_thumb(cov_abs, cf, w)
            except Exception:
                pass

    return {
        "ok": True,
        "video_id": int(video_id),
        "downloaded": True,
        "skipped": False,
        "file_id": int(file_id),
        "relative_path": cov_rel,
        "cover_url": up_url,
    }


def fetch_cover_preview_bytes(settings: EvaSettings, url: str) -> tuple[bytes, str]:
    """安全代理外部封面縮圖預覽（自動帶 Referer 避免防盜鏈破圖）。"""
    safe_url = _validate_public_http_url(url)
    headers = {"Accept": "image/avif,image/webp,image/png,image/jpeg,*/*"}
    if "javbus.com" in safe_url:
        headers["Referer"] = "https://www.javbus.com/"
    elif "jdbstatic.com" in safe_url:
        headers["Referer"] = "https://javdb.com/"
    elif "fc2db.net" in safe_url:
        headers["Referer"] = "https://fc2db.net/"
    elif "contents.fc2.com" in safe_url:
        headers["Referer"] = "https://adult.contents.fc2.com/"
    elif "dmm.co.jp" in safe_url:
        headers["Referer"] = "https://www.dmm.co.jp/"

    client = HttpClient(
        proxy=settings.http_proxy or None,
        timeout=min(15, settings.http_timeout_sec),
        delay_sec=0.0,
        retries=1,
    )
    status, resp_headers, data = client.request_bytes(safe_url, headers=headers, throttle=False)
    if status != 200:
        raise LookupError(f"遠端圖片回應 HTTP {status}")
    if len(data) > _MAX_PROXY_BYTES:
        raise ValueError("遠端圖片超過預覽大小上限")
    ok, info = is_valid_image_bytes(data, min_bytes=1024, min_width=0)
    if not ok:
        raise ValueError(f"遠端內容非有效圖片：{info}")

    ctype = (resp_headers.get("content-type") or "").split(";", 1)[0].strip().lower()
    if not ctype.startswith("image/"):
        guessed, _ = mimetypes.guess_type(urlparse(safe_url).path)
        ctype = guessed or "image/jpeg"
    return data, ctype


_SOURCE_LABELS = {
    "merged": "綜合最佳",
    "javbus": "JavBus",
    "javdb": "JavDB",
    "fanza": "FANZA",
    "fc2": "FC2",
    "fc2db": "FC2DB",
}


def _extract_label_list(val: object) -> list[str]:
    if not isinstance(val, list):
        return []
    out: list[str] = []
    for entry in val:
        if isinstance(entry, dict):
            s = str(entry.get("label") or entry.get("name") or "").strip()
        else:
            s = str(entry or "").strip()
        if s and s != "-" and s not in out:
            out.append(s)
    return out


def lookup_pilot_metadata_candidates(
    settings: EvaSettings,
    *,
    code: str,
    source_factory: Callable[[EvaSettings], Any] | None = None,
) -> dict[str, Any]:
    """依番號向 JAV-Pilot 查詢 Metadata 候選清單（方案 A：綜合最佳＋各單一來源供單選）。"""
    t0 = time.perf_counter()
    raw_code = str(code or "").strip()
    if not raw_code:
        raise ValueError("請輸入要查詢補齊的番號")
    canon_query = normalize_code(raw_code) or raw_code.upper()
    target_sources = (
        ["javdb", "fc2", "fc2db"]
        if canon_query.upper().startswith("FC2")
        else ["javbus", "javdb"]
    )
    factory = source_factory or (lambda cfg: JavPilotSource(cfg))

    candidates: list[dict[str, Any]] = []
    with factory(settings) as src:
        sr = src._run_search(
            canon_query,
            sources=target_sources,
            search_kind="code",
            match="exact",
            sort="relevance",
            result_limit=5,
            fetch_magnets=True,
        )
        res_list = list(sr.get("results") or [])
        if not res_list:
            sr = src._run_search(
                canon_query,
                sources=target_sources,
                search_kind="code",
                match="auto",
                sort="relevance",
                result_limit=5,
                fetch_magnets=True,
            )
            res_list = list(sr.get("results") or [])

    cid = 1
    for rr in res_list:
        if not isinstance(rr, dict):
            continue
        item_code = str(rr.get("canonical_code") or rr.get("code") or canon_query).strip()
        canon_item = normalize_code(item_code) or item_code.upper()
        top_actors = clean_actors(
            [
                str(a.get("name") if isinstance(a, dict) else a)
                for a in (rr.get("actors") or rr.get("actresses") or [])
                if a
            ]
        )
        top_cover = None
        if isinstance(rr.get("cover"), dict) and rr["cover"].get("url"):
            top_cover = upgrade_cover_url(str(rr["cover"]["url"]))
        elif isinstance(rr.get("cover"), str) and rr["cover"].strip():
            top_cover = upgrade_cover_url(rr["cover"].strip())

        sub_candidates: list[dict[str, Any]] = []
        for ss in (rr.get("sources") or []):
            if not isinstance(ss, dict):
                continue
            sid = str(ss.get("source_id") or ss.get("detail_provider") or "unknown").strip().lower()
            det = ss.get("details") if isinstance(ss.get("details"), dict) else {}
            s_title = str(ss.get("title") or det.get("title") or det.get("original_title") or "").strip() or None
            s_rel = str(ss.get("release_date") or det.get("release_date") or "").strip() or None
            makers = _extract_label_list(det.get("makers"))
            directors = _extract_label_list(det.get("directors"))
            series_list = _extract_label_list(det.get("series"))
            actors = clean_actors(_extract_label_list(det.get("actors")))
            r_obj = det.get("rating") if isinstance(det.get("rating"), dict) else {}
            s_rating = float(r_obj["value"]) if r_obj.get("value") not in (None, "", "-") else None
            s_votes = int(r_obj["votes"]) if r_obj.get("votes") not in (None, "", "-") else None
            s_cover = None
            for img in (ss.get("images") or []):
                if isinstance(img, dict) and img.get("url"):
                    s_cover = upgrade_cover_url(str(img["url"]))
                    break
            s_url = str(ss.get("detail_url") or "").strip() or None

            if not any([s_title, s_rel, makers, directors, series_list, actors, s_cover]):
                continue
            sub_candidates.append(
                {
                    "source_key": sid,
                    "source_label": _SOURCE_LABELS.get(sid, sid.upper()),
                    "canonical_code": canon_item,
                    "title": s_title or "",
                    "release_date": s_rel or "",
                    "maker": makers[0] if makers else "",
                    "director": directors[0] if directors else "",
                    "series": series_list[0] if series_list else "",
                    "actors": actors,
                    "rating": s_rating,
                    "votes": s_votes,
                    "cover_url": s_cover,
                    "source_url": s_url,
                }
            )

        merged_er = build_enrich_result("merged", item_code, [rr])
        m = merged_er.metadata
        merged_cand = {
            "source_key": "merged",
            "source_label": _SOURCE_LABELS["merged"],
            "canonical_code": canon_item,
            "title": m.title or "",
            "release_date": m.release_date or "",
            "maker": m.maker or "",
            "director": m.director or "",
            "series": m.series or "",
            "actors": m.actors or top_actors,
            "rating": m.rating,
            "votes": m.votes,
            "cover_url": m.cover_url or top_cover,
            "source_url": m.source_url,
        }

        if len(sub_candidates) >= 2:
            candidates.append({"candidate_id": f"c{cid}", **merged_cand})
            cid += 1
            for sc in sub_candidates:
                candidates.append({"candidate_id": f"c{cid}", **sc})
                cid += 1
        elif len(sub_candidates) == 1:
            sc = sub_candidates[0]
            if not sc["actors"] and top_actors:
                sc["actors"] = top_actors
            if not sc["cover_url"] and top_cover:
                sc["cover_url"] = top_cover
            candidates.append({"candidate_id": f"c{cid}", **sc})
            cid += 1
        elif any([merged_cand["title"], merged_cand["release_date"], merged_cand["maker"], merged_cand["director"], merged_cand["series"], merged_cand["actors"]]):
            candidates.append({"candidate_id": f"c{cid}", **merged_cand})
            cid += 1

    return {
        "query_code": canon_query,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "total": len(candidates),
        "candidates": candidates,
    }


class PilotImportManager:
    """管理 JAV-Pilot 線上查詢勾選寫入 DB 之輕量背景進度任務（保留最近 50 筆於記憶體＋稽核寫入 ingestion_runs）。"""

    _MAX_HISTORY = 50

    def __init__(self, settings: EvaSettings, *, readonly: bool = False) -> None:
        self.settings = settings
        self.readonly = readonly
        self._lock = threading.Lock()
        self._tasks: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._logger = EvaLogger(program="eva-pilot-import", min_level="info")

    def _snapshot(self, task: dict[str, Any]) -> dict[str, Any]:
        return {
            **task,
            "results": list(task["results"]),
        }

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        with self._lock:
            task = self._tasks.get(task_id)
            return self._snapshot(task) if task is not None else None

    def start_import(
        self,
        items: list[dict[str, Any]],
        *,
        download_cover: bool = True,
        sync: bool = False,
        source_factory: Callable[[EvaSettings], Any] | None = None,
        cover_downloader: Callable[[HttpClient, str, Path], tuple[bool, int, str]] | None = None,
    ) -> dict[str, Any]:
        if self.readonly:
            raise PermissionError("目前為唯讀查詢模式，已停用線上匯入與寫入操作")
        if not items:
            raise ValueError("請至少勾選一筆要寫入資料庫的作品")
        if len(items) > _MAX_IMPORT_BATCH:
            raise ValueError(f"單次最多匯入 {_MAX_IMPORT_BATCH} 筆作品（目前 {len(items)} 筆）")

        task_id = f"imp_{uuid.uuid4().hex[:12]}"
        task: dict[str, Any] = {
            "task_id": task_id,
            "status": "running",
            "total_items": len(items),
            "completed_items": 0,
            "created_count": 0,
            "updated_count": 0,
            "failed_count": 0,
            "magnets_total": 0,
            "covers_downloaded": 0,
            "current_code": None,
            "download_cover": bool(download_cover),
            "results": [],
            "started_at": now_utc8_str(),
            "finished_at": None,
        }
        with self._lock:
            self._tasks[task_id] = task
            while len(self._tasks) > self._MAX_HISTORY:
                self._tasks.popitem(last=False)

        if sync:
            self._run_import(task_id, items, download_cover=download_cover, source_factory=source_factory, cover_downloader=cover_downloader)
            return self.get_task(task_id) or task

        th = threading.Thread(
            target=self._run_import,
            args=(task_id, items),
            kwargs={
                "download_cover": download_cover,
                "source_factory": source_factory,
                "cover_downloader": cover_downloader,
            },
            name=f"eva-pilot-{task_id}",
            daemon=True,
        )
        th.start()
        with self._lock:
            return self._snapshot(self._tasks[task_id])

    def _update_task(self, task_id: str, **fields: Any) -> None:
        with self._lock:
            t = self._tasks.get(task_id)
            if t is not None:
                t.update(fields)

    def _append_result(self, task_id: str, rec: dict[str, Any]) -> None:
        with self._lock:
            t = self._tasks.get(task_id)
            if t is None:
                return
            t["results"].append(rec)
            t["completed_items"] += 1
            if rec["action"] == "created":
                t["created_count"] += 1
            elif rec["action"] == "updated":
                t["updated_count"] += 1
            else:
                t["failed_count"] += 1
            t["magnets_total"] += int(rec.get("magnets_count") or 0)
            if rec.get("cover_downloaded"):
                t["covers_downloaded"] += 1

    def _run_import(
        self,
        task_id: str,
        items: list[dict[str, Any]],
        *,
        download_cover: bool = True,
        source_factory: Callable[[EvaSettings], Any] | None = None,
        cover_downloader: Callable[[HttpClient, str, Path], tuple[bool, int, str]] | None = None,
    ) -> None:
        started_at = now_utc8_str()
        need_fetch = any(not bool(it.get("magnets_loaded")) for it in items)
        factory = source_factory or (lambda cfg: JavPilotSource(cfg))
        dl_fn = cover_downloader or download_and_validate_cover

        http_client = HttpClient(
            proxy=self.settings.http_proxy or None,
            timeout=self.settings.http_timeout_sec,
            delay_sec=0.15,
            retries=1,
        )

        src_cm = None
        src = None
        try:
            if need_fetch:
                src_cm = factory(self.settings)
                src = src_cm.__enter__()

            conn = connect_db(self.settings.db_path, busy_timeout_ms=self.settings.busy_timeout_ms, read_only=False)
            try:
                root_ids = ensure_storage_roots(conn, self.settings)
                cover_root_id = root_ids.get("EVA_COVERS")
                existing_cov_rels: set[str] = set()
                if cover_root_id is not None:
                    existing_cov_rels = {
                        str(r["relative_path"]).lower()
                        for r in conn.execute(
                            "SELECT relative_path FROM media_files WHERE storage_root_id = ? AND status = 'present'",
                            (cover_root_id,),
                        ).fetchall()
                    }
                conn.commit()

                imported_series: list[str] = []
                with EvaWriter(conn=conn, auto_fts=True) as writer:
                    for it in items:
                        raw_code = str(it.get("canonical_code") or it.get("raw_code") or "").strip()
                        canon = normalize_code(raw_code)
                        if not canon:
                            self._append_result(
                                task_id,
                                {"canonical_code": raw_code or "-", "action": "failed", "error": "缺少有效番號"},
                            )
                            continue

                        self._update_task(task_id, current_code=canon)
                        try:
                            title = it.get("title")
                            orig_title = it.get("original_title")
                            release_date = it.get("release_date")
                            actors = list(it.get("actors") or [])
                            director = it.get("director")
                            maker = it.get("maker")
                            series = it.get("series")
                            rating = it.get("rating")
                            votes = it.get("votes")
                            cover_url = it.get("cover_url")
                            source_url = it.get("source_url")
                            source_name = str(it.get("source") or "javbus")
                            query_note = it.get("query_note") or f"(Online Import: {canon})"
                            mags = list(it.get("magnets") or [])

                            if not bool(it.get("magnets_loaded")) and src is not None:
                                er = src.fetch_by_code(canon, fetch_magnets=True)
                                if er is not None:
                                    m = er.metadata
                                    title = m.title or title
                                    orig_title = m.original_title or orig_title
                                    release_date = m.release_date or release_date
                                    if m.actors:
                                        actors = list(m.actors)
                                    director = m.director or director
                                    maker = m.maker or maker
                                    series = m.series or series
                                    rating = m.rating if m.rating is not None else rating
                                    votes = m.votes if m.votes is not None else votes
                                    cover_url = m.cover_url or cover_url
                                    source_url = m.source_url or source_url
                                    mags = [pm.to_dict() for pm in (er.magnets or [])]
                                if self.settings.request_delay_sec > 0 and source_factory is None:
                                    time.sleep(max(0.25, self.settings.request_delay_sec))

                            existed = writer.resolve_video_id_by_code(canon) is not None
                            vid = writer.upsert_crawled_video(
                                raw_code=canon,
                                source=source_name,
                                title=title,
                                original_title=orig_title,
                                release_date=release_date,
                                actors=actors,
                                director=director,
                                maker=maker,
                                series=series,
                                rating=float(rating) if rating not in (None, "", "-") else None,
                                votes=int(votes) if votes not in (None, "", "-") else None,
                                query_note=query_note,
                                cover_url=upgrade_cover_url(str(cover_url)) if cover_url else None,
                                source_url=source_url,
                                magnets=mags,
                                ts=now_utc8_str(),
                            )
                            if series:
                                imported_series.append(str(series))

                            cover_downloaded = False
                            cover_note: str | None = None
                            if download_cover and cover_url and cover_root_id is not None:
                                has_cov = (
                                    int(
                                        conn.execute(
                                            "SELECT COUNT(*) FROM media_files WHERE video_id = ? AND asset_type IN ('cover', 'fanart') AND status = 'present'",
                                            (vid,),
                                        ).fetchone()[0]
                                        or 0
                                    )
                                    > 0
                                )
                                if not has_cov:
                                    up_url = upgrade_cover_url(str(cover_url))
                                    ext = PurePosixPath(up_url.split("?", 1)[0]).suffix.lower()
                                    if ext not in (".jpg", ".jpeg", ".png", ".webp"):
                                        ext = ".jpg"
                                    cov_dir_rel = compute_coded_target_dir(canon)
                                    cov_rel = choose_non_duplicate_relpath(
                                        cov_dir_rel, f"{canon}-cover{ext}", existing_cov_rels
                                    )
                                    cov_abs = self.settings.cover_dir / cov_rel
                                    ok, _, info_msg = dl_fn(http_client, up_url, cov_abs)
                                    if ok and cov_abs.is_file():
                                        st = cov_abs.stat()
                                        existing_cov_rels.add(cov_rel.lower())
                                        writer.upsert_media_file_and_location(
                                            video_id=vid,
                                            storage_root_id=cover_root_id,
                                            relative_path=cov_rel,
                                            size_bytes=int(st.st_size),
                                            mtime_ns=int(st.st_mtime_ns),
                                            inode=int(st.st_ino),
                                            dev_id=int(st.st_dev),
                                            quick_hash=compute_quick_hash(cov_abs),
                                            asset_type="cover",
                                            is_primary=1,
                                            evidence_source="web_pilot_import",
                                            origin_tag="jav_pilot_online",
                                            ts=now_utc8_str(),
                                        )
                                        cover_downloaded = True
                                        if pillow_available():
                                            for w in DEFAULT_THUMB_WIDTHS:
                                                try:
                                                    cf = build_thumb_cache_path(
                                                        self.settings.thumb_cache_dir, cov_rel, w
                                                    )
                                                    generate_webp_thumb(cov_abs, cf, w)
                                                except Exception:
                                                    pass
                                    else:
                                        cover_note = f"封面未下載：{info_msg}"

                            self._append_result(
                                task_id,
                                {
                                    "canonical_code": canon,
                                    "video_id": vid,
                                    "action": "updated" if existed else "created",
                                    "magnets_count": len(mags),
                                    "cover_downloaded": cover_downloaded,
                                    "cover_note": cover_note,
                                },
                            )
                        except Exception as exc:
                            self._append_result(
                                task_id,
                                {
                                    "canonical_code": canon,
                                    "action": "failed",
                                    "error": f"{type(exc).__name__}: {exc}",
                                },
                            )

                    snap = self.get_task(task_id) or {}
                    writer.record_ingestion_run(
                        runner_type="web_pilot_import",
                        target=f"{len(items)} items",
                        started_at=started_at,
                        status="completed",
                        items_scanned=len(items),
                        items_added=int(snap.get("created_count") or 0),
                        items_updated=int(snap.get("updated_count") or 0),
                        error_count=int(snap.get("failed_count") or 0),
                        summary={
                            "task_id": task_id,
                            "magnets_total": int(snap.get("magnets_total") or 0),
                            "covers_downloaded": int(snap.get("covers_downloaded") or 0),
                            "download_cover": bool(download_cover),
                        },
                    )
                conn.commit()
            finally:
                conn.close()

            if self.settings.auto_translate_series and imported_series:
                try:
                    from eva.services.translator import translate_missing_series

                    translate_missing_series(
                        self.settings.db_path,
                        candidate_names=imported_series,
                        busy_timeout_ms=self.settings.busy_timeout_ms,
                        timeout=min(15.0, float(self.settings.http_timeout_sec)),
                        proxy=self.settings.http_proxy,
                        logger=self._logger,
                    )
                except Exception as exc:
                    self._logger.warning(
                        f"線上匯入自動補翻系列失敗（已略過）：{type(exc).__name__}: {exc}"
                    )

            self._update_task(task_id, status="completed", current_code=None, finished_at=now_utc8_str())
        except Exception as exc:
            self._logger.error(f"線上匯入任務 {task_id} 發生例外：{type(exc).__name__}: {exc}")
            self._update_task(
                task_id,
                status="failed",
                current_code=None,
                error=f"{type(exc).__name__}: {exc}",
                finished_at=now_utc8_str(),
            )
        finally:
            if src_cm is not None:
                try:
                    src_cm.__exit__(None, None, None)
                except Exception:
                    pass
