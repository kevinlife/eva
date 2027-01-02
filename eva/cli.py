"""Project Eva 統一命令列介面（全繁體中文 --help、純 .env、stdout/--logfile）。"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from eva.core.db import backup_db, connect_db
from eva.core.eva_writer import EvaWriter, now_utc8_str
from eva.core.logger import EvaLogger, now_file_ts
from eva.core.settings import load_settings
from eva.services.cover_migrator import run_migrate_covers
from eva.services.dedup import run_dedup
from eva.services.downloader import query_best_magnets, run_download, run_status
from eva.services.enricher import run_enrich
from eva.services.scanner import run_scan
from eva.services.thumbs import DEFAULT_THUMB_WIDTHS, run_build_thumbs
from eva.services.viewer_exporter import run_export_viewer
from eva.sources.jav_pilot import JavPilotSource, parse_fetch_spec


def _build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--env-file",
        type=Path,
        default=argparse.SUPPRESS,
        help="指定 .env 設定檔路徑（預設自動搜尋專案目錄 .env 或 /vol1/1000/Share/_env/Eva.dev.env）。",
    )
    common.add_argument(
        "--logfile",
        type=str,
        default=argparse.SUPPRESS,
        help="選配日誌檔路徑（支援 {program} 與 {timestamp}，未指定時不寫檔；--help 時絕不建立目錄）。",
    )
    common.add_argument(
        "--log-level",
        choices=("debug", "info", "warning", "error"),
        default=argparse.SUPPRESS,
        help="日誌輸出等級（預設：info）。",
    )

    parser = argparse.ArgumentParser(
        prog="eva",
        parents=[common],
        description="Project Eva — 統一影音庫存 (mv.db)、多來源磁力、AVS 增量掃描、影片去重與 Metadata/封面補完工具。",
    )

    sub = parser.add_subparsers(dest="command", required=True, metavar="子命令")

    # fetch
    p_fetch = sub.add_parser("fetch", parents=[common], help="自 JAV-Pilot 抓取榜單／番號／演員磁力與 Metadata 並直接寫入 mv.db。")
    p_fetch.add_argument(
        "spec",
        nargs="?",
        default="tophot:10",
        help='抓取規格："tophot:<N>"、"topnew:<N>"、"id:<番號>" 或 "actors:<演員>[:上限]"（預設：tophot:10）。',
    )

    # scan
    p_scan = sub.add_parser("scan", parents=[common], help="增量掃描 EVA_AVS_ROOT（或指定獨立集群如 JCD_FC2），處理新增、跨池搬移認領與消失留痕。")
    mode_scan = p_scan.add_mutually_exclusive_group()
    mode_scan.add_argument("--dry-run", action="store_true", help="唯讀預覽掃描結果（預設）。")
    mode_scan.add_argument("--apply", action="store_true", help="正式寫入掃描結果至 mv.db。")
    p_scan.add_argument("--backfill-hash", action="store_true", help="順便補計算缺失的 quick_hash 指紋。")
    p_scan.add_argument("--root", type=str, default="JCD_AVS", help="指定掃描儲存池代碼（預設：JCD_AVS；可設 JCD_FC2 或 all 掃描主庫＋全部獨立集群）。")
    p_scan.add_argument("--reconcile-csd-prefix", type=str, default=None, help="對帳 CSD_VOL02 底下指定前綴的殘留紀錄（例：FC2），確認雙池皆無後標記 missing。")

    # dedup
    p_dedup = sub.add_parser("dedup", parents=[common], help="AVS A-Z 影片分層去重（L1 同檔 + L2 _NNN 資料夾直接刪除；L3 僅報告；L4 分段保護）。")
    mode_dedup = p_dedup.add_mutually_exclusive_group()
    mode_dedup.add_argument("--dry-run", action="store_true", help="唯讀預覽去重清單（預設）。")
    mode_dedup.add_argument("--apply", action="store_true", help="正式執行去重並留存紀錄於 mv.db。")
    p_dedup.add_argument("--levels", type=str, default="L1,L2", help="指定去重層級，逗號分隔（預設：L1,L2）。")
    p_dedup.add_argument(
        "--mode",
        choices=("delete", "quarantine"),
        default="delete",
        help="移除方式：delete（直接刪除，預設）或 quarantine（移至隔離區）。",
    )
    p_dedup.add_argument("--include-l3", action="store_true", help="高風險：將 L3 同片多版本一併納入處理。")

    # enrich
    p_enr = sub.add_parser("enrich", parents=[common], help="透過多來源 Fallback 鏈補齊 mv.db 缺漏的 Metadata 與封面。")
    p_enr.add_argument("--metadata", action="store_true", help="補齊缺漏的 Metadata（未指定 --metadata/--cover 時兩者皆執行）。")
    p_enr.add_argument("--cover", action="store_true", help="補齊並下載缺漏的封面原圖。")
    p_enr.add_argument("--upgrade-small-covers", action="store_true", help="重抓低解析度小封面（寬 < 400px 或 < 50KB）並以高解析度大圖覆蓋。")
    p_enr.add_argument("--min-cover-width", type=int, default=400, help="封面最小寬度門檻（像素，預設：400）。")
    p_enr.add_argument("--only-missing-any", action="store_true", help="連同缺發行日／片商／演員的作品一併補完（預設僅補缺片名）。")
    p_enr.add_argument("--code", type=str, default=None, help="僅補完指定單一番號。")
    p_enr.add_argument("--limit", type=int, default=None, help="最多處理筆數上限。")
    p_enr.add_argument("--sources", type=str, default=None, help="覆寫來源順序（例：jav_pilot,javbus）。")
    p_enr.add_argument("--dry-run", action="store_true", help="僅查詢預覽，不寫入資料庫或下載封面。")

    # magnet
    p_mag = sub.add_parser("magnet", parents=[common], help="查詢 mv.db 最佳磁力連結（並顯示 NAS 在庫狀態）。")
    p_mag.add_argument("spec", help='查詢規格："id:<番號>" 或 "actors:<演員>"。')

    # download
    p_dl = sub.add_parser("download", parents=[common], help="將 mv.db 中 BestChoice 磁力送出至 115lite 或 aria2。")
    p_dl.add_argument("spec", help='下載規格："id:<番號>" 或 "actors:<演員>[:上限]"。')
    p_dl.add_argument("--dltool", choices=("115lite", "aria2"), default="115lite", help="下載後端（預設：115lite）。")
    p_dl.add_argument("--dry-run", action="store_true", help="僅預覽送出清單，不實際發送任務。")

    # status
    p_st = sub.add_parser("status", parents=[common], help="查詢 115lite 或 aria2 下載進度。")
    p_st.add_argument("--dltool", choices=("115lite", "aria2"), default="115lite", help="下載後端（預設：115lite）。")

    # recompute
    sub.add_parser("recompute", parents=[common], help="全表重算磁力旗標（has_ch_sub / is_uncensored / is_best_choice，_LTX 優先）。")

    # backup
    p_bk = sub.add_parser("backup", parents=[common], help="執行 mv.db SQLite 線上熱備份至 EVA_BACKUP_DIR。")
    p_bk.add_argument("--output", type=Path, default=None, help="自訂備份檔案路徑。")

    # migrate-covers
    p_mc = sub.add_parser("migrate-covers", parents=[common], help="將 SPA AVS 底下所有封面圖片安全搬移至本機 EVA_COVER_DIR（結構相同）。")
    mode_mc = p_mc.add_mutually_exclusive_group()
    mode_mc.add_argument("--dry-run", action="store_true", help="唯讀預覽待搬移圖片清單（預設）。")
    mode_mc.add_argument("--apply", action="store_true", help="正式搬移（SHA-256 驗證後刪原圖）並更新 mv.db。")
    p_mc.add_argument("--alpha-only", action="store_true", help="僅搬移首字 A-Z 目錄（預設全部含 0/ 與 !/）。")

    # thumbs
    p_th = sub.add_parser("thumbs", parents=[common], help="預先批次產生與 EVA_COVERS 鏡像子目錄結構一致的 WebP 縮圖快取。")
    mode_th = p_th.add_mutually_exclusive_group()
    mode_th.add_argument("--dry-run", action="store_true", help="唯讀預覽待產生縮圖數量（預設）。")
    mode_th.add_argument("--apply", action="store_true", help="正式產生 WebP 縮圖至 EVA_THUMB_CACHE_DIR。")
    p_th.add_argument(
        "--widths",
        type=str,
        default=",".join(str(w) for w in DEFAULT_THUMB_WIDTHS),
        help="逗號分隔縮圖寬度清單，例：320,560,960（預設：320,560,960）。",
    )
    p_th.add_argument("--limit", type=int, default=None, help="限制最多處理多少張「縮圖不完整」的原圖（自動略過已完成者）。")
    p_th.add_argument("--code", type=str, default=None, help="僅處理指定單一番號。")
    p_th.add_argument("--force", action="store_true", help="強制重建已存在的縮圖快取。")

    # export-viewer
    p_ev = sub.add_parser(
        "export-viewer",
        parents=[common],
        help="匯出極簡唯讀查詢包（eva-viewer/），不含爬蟲、掃描、去重與任何憑證。",
    )
    p_ev.add_argument(
        "--output",
        type=Path,
        default=Path("dist-viewer"),
        help="輸出目錄（預設：./dist-viewer）。",
    )
    p_ev.add_argument("--with-db", action="store_true", help="一併透過 SQLite Online Backup 匯出無 WAL 的乾淨 data/mv.db。")
    p_ev.add_argument("--compact-db", action="store_true", help="搭配 --with-db 使用：清除 raw_json 與錯誤紀錄並執行 VACUUM 瘦身。")
    p_ev.add_argument("--dist-dir", type=Path, default=None, help="自訂已編譯前端 dist 目錄（預設：web-react/dist）。")

    # stats
    sub.add_parser("stats", parents=[common], help="顯示 mv.db 健康度與資料筆數摘要。")

    # translate-series
    p_ts = sub.add_parser(
        "translate-series",
        parents=[common],
        help="掃描 videos 中尚未翻譯的系列（Series），透過免費端點補齊繁體中文對照至 series_translations（INSERT OR IGNORE）。",
    )
    mode_ts = p_ts.add_mutually_exclusive_group()
    mode_ts.add_argument("--dry-run", action="store_true", help="唯讀預覽待翻譯系列清單（預設）。")
    mode_ts.add_argument("--apply", action="store_true", help="正式呼叫免費端點並寫入 series_translations。")
    p_ts.add_argument("--limit", type=int, default=None, help="最多處理筆數上限。")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    # 必須先 parse_args 完成再開啟 logfile，確保 --help 絕不建立目錄或寫檔
    args = parser.parse_args(argv)
    args.env_file = getattr(args, "env_file", None)
    args.logfile = getattr(args, "logfile", None)
    args.log_level = getattr(args, "log_level", "info")

    logger = EvaLogger(
        program="eva",
        min_level=args.log_level,
        logfile_pattern=args.logfile,
    )
    try:
        try:
            settings = load_settings(args.env_file)
        except Exception as exc:
            logger.error(f"載入 .env 組態失敗：{exc}")
            return 1
        settings.register_secrets(logger)
        logger.debug(f"使用組態檔：{settings.env_file or '(純環境變數/預設值)'}")

        cmd = args.command
        if cmd == "migrate-covers":
            dry = not args.apply
            rep = run_migrate_covers(settings, logger, dry_run=dry, alpha_only=args.alpha_only)
            return 0 if rep.errors == 0 else 1

        if cmd == "thumbs":
            dry = not args.apply
            try:
                widths = tuple(int(x.strip()) for x in args.widths.split(",") if x.strip())
            except ValueError:
                logger.error(f"無效的 --widths 參數：{args.widths}")
                return 2
            rep = run_build_thumbs(
                settings,
                logger,
                dry_run=dry,
                widths=widths,
                limit=args.limit,
                force=args.force,
                code=args.code,
            )
            return 0 if rep.errors == 0 else 1

        if cmd == "export-viewer":
            run_export_viewer(
                settings,
                logger,
                output_dir=args.output,
                with_db=args.with_db,
                compact_db=args.compact_db,
                dist_dir=args.dist_dir,
            )
            return 0

        if cmd == "stats":
            conn = connect_db(settings.db_path, busy_timeout_ms=settings.busy_timeout_ms, read_only=True)
            try:
                counts = {
                    t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                    for t in (
                        "storage_roots", "videos", "video_code_aliases", "actors",
                        "video_actors", "media_files", "physical_locations",
                        "location_transitions", "video_sources", "magnets", "magnet_sources",
                    )
                }
                no_title = conn.execute(
                    "SELECT COUNT(*) FROM videos WHERE merged_into_video_id IS NULL AND (title IS NULL OR TRIM(title)='')"
                ).fetchone()[0]
                no_cover = conn.execute(
                    """
                    SELECT COUNT(*) FROM videos v
                    WHERE v.merged_into_video_id IS NULL
                      AND NOT EXISTS (SELECT 1 FROM media_files mf WHERE mf.video_id=v.video_id AND mf.asset_type IN ('cover','fanart') AND mf.status='present')
                    """
                ).fetchone()[0]
                best_cnt = conn.execute("SELECT COUNT(*) FROM magnets WHERE is_best_choice=1").fetchone()[0]
                ltx_cnt = conn.execute("SELECT COUNT(*) FROM magnets WHERE is_ltx=1").fetchone()[0]
                db_sz = settings.db_path.stat().st_size if settings.db_path.exists() else 0
            finally:
                conn.close()
            logger.summary(
                f"mv.db 統計摘要（{settings.db_path}）",
                [
                    f"檔案大小：{db_sz:,} bytes",
                    f"storage_roots={counts['storage_roots']}｜videos={counts['videos']}｜aliases={counts['video_code_aliases']}",
                    f"actors={counts['actors']}｜video_actors={counts['video_actors']}｜video_sources={counts['video_sources']}",
                    f"media_files={counts['media_files']}｜physical_locations={counts['physical_locations']}｜location_transitions={counts['location_transitions']}",
                    f"magnets={counts['magnets']}（best={best_cnt}, LTX={ltx_cnt}）｜magnet_sources={counts['magnet_sources']}",
                    f"缺片名 (code_only)：{no_title}｜缺本機封面：{no_cover}",
                ],
            )
            return 0

        if cmd == "backup":
            dst = args.output or (settings.backup_dir / f"mv_{now_file_ts()}.db")
            sz = backup_db(settings.db_path, dst)
            logger.ok(f"已完成線上熱備份：{dst}（{sz:,} bytes）")
            return 0

        if cmd == "recompute":
            with EvaWriter(settings.db_path, busy_timeout_ms=settings.busy_timeout_ms) as writer:
                st = writer.recompute_all_magnet_flags()
            logger.summary(
                "磁力旗標重算完成",
                [f"{k}={v}" for k, v in st.items()],
            )
            return 0

        if cmd == "fetch":
            try:
                parse_fetch_spec(args.spec)
            except ValueError as exc:
                logger.error(str(exc))
                return 2
            started_at = now_utc8_str()
            with JavPilotSource(settings, logger) as src:
                results = src.discover(args.spec)
            mag_total = 0
            fetched_series: list[str] = []
            with EvaWriter(settings.db_path, busy_timeout_ms=settings.busy_timeout_ms) as writer:
                for er in results:
                    m = er.metadata
                    if not m.raw_code:
                        continue
                    mag_dicts = [pm.to_dict() for pm in er.magnets]
                    mag_total += len(mag_dicts)
                    if m.series:
                        fetched_series.append(str(m.series))
                    writer.upsert_crawled_video(
                        raw_code=m.raw_code,
                        source=m.source,
                        title=m.title,
                        original_title=m.original_title,
                        release_date=m.release_date,
                        actors=m.actors,
                        director=m.director,
                        maker=m.maker,
                        series=m.series,
                        rating=m.rating,
                        votes=m.votes,
                        query_note=m.query_note,
                        cover_url=m.cover_url,
                        source_url=m.source_url,
                        magnets=mag_dicts,
                        ts=started_at,
                    )
                writer.record_ingestion_run(
                    runner_type="jav_pilot_fetch",
                    target=args.spec,
                    started_at=started_at,
                    status="completed",
                    items_scanned=len(results),
                    items_added=len(results),
                    summary={"spec": args.spec, "magnets_seen": mag_total},
                )
            if settings.auto_translate_series and fetched_series:
                try:
                    from eva.services.translator import translate_missing_series

                    translate_missing_series(
                        settings.db_path,
                        candidate_names=fetched_series,
                        busy_timeout_ms=settings.busy_timeout_ms,
                        timeout=min(15.0, float(settings.http_timeout_sec)),
                        proxy=settings.http_proxy,
                        logger=logger,
                    )
                except Exception as exc:
                    logger.warning(f"fetch 自動補翻系列失敗（已略過）：{type(exc).__name__}: {exc}")
            logger.summary(
                f"JAV-Pilot 抓取完成（{args.spec}）",
                [f"處理作品：{len(results)} 筆｜寫入/更新磁力：{mag_total} 條｜資料庫：{settings.db_path}"],
            )
            return 0

        if cmd == "translate-series":
            from eva.services.translator import translate_missing_series

            dry = not args.apply
            res = translate_missing_series(
                settings.db_path,
                limit=args.limit,
                dry_run=dry,
                busy_timeout_ms=settings.busy_timeout_ms,
                timeout=min(15.0, float(settings.http_timeout_sec)),
                proxy=settings.http_proxy,
                logger=logger,
            )
            tag = "預覽模式（未寫入）" if dry else "已寫入 mv.db"
            details = [
                f"資料庫：{settings.db_path}",
                f"待翻譯系列總數：{res['missing_total']}｜本次處理：{res['attempted']}",
                f"新增寫入：{res['translated']}｜失敗：{res['failed']}",
            ]
            for it in (res.get("items") or [])[:20]:
                if dry:
                    details.append(f"  - {it['series_name']}")
                else:
                    details.append(f"  - {it['series_name']} → {it['name_zh']} [{it['provider']}]")
            if len(res.get("items") or []) > 20:
                details.append(f"  … 其餘 {len(res['items']) - 20} 筆略")
            logger.summary(f"未翻譯系列補齊完成（{tag}）", details)
            return 0

        if cmd == "scan":
            dry = not args.apply
            root_arg = (args.root or "JCD_AVS").strip()
            if root_arg.lower() == "all":
                targets = [("JCD_AVS", None)] + [
                    (er.root_code, er.code_prefix or None) for er in settings.extra_roots
                ]
            else:
                targets = [(root_arg.upper(), args.reconcile_csd_prefix)]
            any_aborted = False
            for rc, csd_pfx in targets:
                rep = run_scan(
                    settings,
                    logger,
                    dry_run=dry,
                    backfill_hash=args.backfill_hash,
                    root_code=rc,
                    reconcile_csd_prefix=csd_pfx,
                )
                if rep.safety_aborted:
                    any_aborted = True
            return 1 if any_aborted else 0

        if cmd == "dedup":
            dry = not args.apply
            levels = tuple(x.strip().upper() for x in args.levels.split(",") if x.strip())
            rep = run_dedup(
                settings,
                logger,
                dry_run=dry,
                mode=args.mode,
                levels=levels,
                include_l3=args.include_l3,
            )
            return 0 if rep.errors == 0 else 1

        if cmd == "enrich":
            want_meta = args.metadata or (not args.metadata and not args.cover and not args.upgrade_small_covers)
            want_cov = args.cover or args.upgrade_small_covers or (not args.metadata and not args.cover)
            src_names = [s.strip() for s in args.sources.split(",") if s.strip()] if args.sources else None
            rep = run_enrich(
                settings,
                logger,
                want_metadata=want_meta,
                want_cover=want_cov,
                only_missing_any=args.only_missing_any,
                upgrade_small_covers=args.upgrade_small_covers,
                min_cover_width=args.min_cover_width,
                code=args.code,
                limit=args.limit,
                source_names=src_names,
                dry_run=args.dry_run,
            )
            return 0 if rep.errors == 0 else 1

        if cmd == "magnet":
            return query_best_magnets(settings, logger, args.spec)

        if cmd == "download":
            return run_download(settings, logger, args.spec, args.dltool, args.dry_run)

        if cmd == "status":
            return run_status(settings, logger, args.dltool)

        logger.error(f"未知子命令：{cmd}")
        return 2
    except ValueError as exc:
        logger.error(str(exc))
        return 2
    except Exception as exc:
        logger.error(f"執行失敗：{type(exc).__name__}: {exc}")
        return 1
    finally:
        logger.close()


if __name__ == "__main__":
    sys.exit(main())
