#!/usr/bin/env python3
"""將永久刪除的舊儲存池執行「軟退役」（方案 A，遵守 Append-Only Provenance）。

功能：
1. 將指定儲存池設為 is_active = 0, is_legacy = 1。
2. 將其底下 status='present' 的 media_files 標記為 status='deleted'。
3. 將其底下 location_state='active' 的 physical_locations 標記為 location_state='deleted'，補上 departed_at。
4. 針對每個異動的位置節點，於 location_transitions 追加一筆 action='delete' 遷移紀錄，保留完整歷史。
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from eva.core.db import connect_db
from eva.core.logger import EvaLogger
from eva.core.settings import load_settings

DEFAULT_RETIRE_ROOTS = (
    "CSD_CACHEDEV3",
    "CSD_VOL02",
    "LEGACY_ORIGIN_TXT",
    "PSE_CACHEDEV3",
)


def _now_utc8() -> str:
    tz_utc8 = timezone(timedelta(hours=8))
    return datetime.now(tz_utc8).strftime("%Y-%m-%d %H:%M:%S")


def retire_roots(
    db_path: Path,
    root_codes: list[str],
    *,
    apply: bool,
    logger: EvaLogger,
) -> dict[str, int]:
    """對指定儲存池執行軟退役預覽或實際寫入。"""
    codes = [c.strip().upper() for c in root_codes if c.strip()]
    if not codes:
        logger.error("未指定任何有效的儲存池代碼")
        raise ValueError("未指定任何有效的儲存池代碼")

    conn = connect_db(db_path, read_only=not apply)
    try:
        ph = ",".join("?" for _ in codes)
        rows = conn.execute(
            f"""
            SELECT root_id, root_code, display_name, is_active, is_legacy
            FROM storage_roots
            WHERE UPPER(root_code) IN ({ph})
            ORDER BY root_code
            """,
            codes,
        ).fetchall()

        found_codes = {str(r["root_code"]).upper() for r in rows}
        for missing in [c for c in codes if c not in found_codes]:
            logger.warning(f"資料庫中找不到儲存池：{missing}")

        if not rows:
            return {"roots": 0, "media_files": 0, "locations": 0, "transitions": 0}

        root_ids = [int(r["root_id"]) for r in rows]
        id_ph = ",".join("?" for _ in root_ids)

        mf_cnt = int(
            conn.execute(
                f"SELECT COUNT(*) FROM media_files WHERE storage_root_id IN ({id_ph}) AND status = 'present'",
                root_ids,
            ).fetchone()[0]
        )
        pl_rows = conn.execute(
            f"""
            SELECT location_id, video_id, file_id, location_type, sha256, quick_hash
            FROM physical_locations
            WHERE storage_root_id IN ({id_ph}) AND location_state = 'active'
            """,
            root_ids,
        ).fetchall()
        pl_cnt = len(pl_rows)

        for r in rows:
            logger.info(
                f"目標儲存池：{r['root_code']}（{r['display_name']}）"
                f"｜目前 is_active={r['is_active']}, is_legacy={r['is_legacy']}"
            )

        now_str = _now_utc8()
        batch_id = f"retire-legacy-{now_str[:10].replace('-', '')}"

        if apply:
            with conn:
                conn.execute(
                    f"""
                    UPDATE storage_roots
                    SET is_active = 0, is_legacy = 1
                    WHERE root_id IN ({id_ph})
                    """,
                    root_ids,
                )
                if mf_cnt > 0:
                    conn.execute(
                        f"""
                        UPDATE media_files
                        SET status = 'deleted', last_seen_at = ?
                        WHERE storage_root_id IN ({id_ph}) AND status = 'present'
                        """,
                        [now_str, *root_ids],
                    )
                if pl_cnt > 0:
                    conn.execute(
                        f"""
                        UPDATE physical_locations
                        SET location_state = 'deleted',
                            departed_at = COALESCE(departed_at, ?),
                            last_seen_at = ?
                        WHERE storage_root_id IN ({id_ph}) AND location_state = 'active'
                        """,
                        [now_str, now_str, *root_ids],
                    )
                    conn.executemany(
                        """
                        INSERT INTO location_transitions (
                            video_id, file_id, from_location_id, to_location_id,
                            granularity, action, batch_id, sha256, quick_hash,
                            occurred_at, note
                        ) VALUES (?, ?, ?, NULL, ?, 'delete', ?, ?, ?, ?, ?)
                        """,
                        [
                            (
                                int(pl["video_id"]),
                                int(pl["file_id"]) if pl["file_id"] is not None else None,
                                int(pl["location_id"]),
                                "folder" if str(pl["location_type"]) == "folder" else "file",
                                batch_id,
                                pl["sha256"],
                                pl["quick_hash"],
                                now_str,
                                "儲存池永久退役（方案 A 軟退役，保留歷史位置紀錄）",
                            )
                            for pl in pl_rows
                        ],
                    )

        mode_label = "已套用" if apply else "預覽模式（未寫入）"
        logger.summary(
            f"舊儲存池軟退役完成（{mode_label}）",
            [
                f"資料庫：{db_path}",
                f"儲存池數量：{len(rows)}（{', '.join(str(r['root_code']) for r in rows)}）",
                f"media_files present → deleted：{mf_cnt}",
                f"physical_locations active → deleted：{pl_cnt}",
                f"location_transitions 新增 delete 稽核紀錄：{pl_cnt}",
            ],
        )
        return {
            "roots": len(rows),
            "media_files": mf_cnt,
            "locations": pl_cnt,
            "transitions": pl_cnt,
        }
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="retire_legacy_roots",
        description="將永久刪除的舊儲存池執行軟退役（保留歷史位置與遷移紀錄）",
    )
    parser.add_argument(
        "--db",
        type=str,
        default="",
        help="指定 mv.db 路徑（預設讀取 EVA_DB_PATH 或 .env）",
    )
    parser.add_argument(
        "--roots",
        type=str,
        default=",".join(DEFAULT_RETIRE_ROOTS),
        help="以逗號分隔的儲存池代碼（預設：CSD_CACHEDEV3,CSD_VOL02,LEGACY_ORIGIN_TXT,PSE_CACHEDEV3）",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="僅預覽將異動的筆數，不寫入資料庫")
    mode.add_argument("--apply", action="store_true", help="實際執行軟退役並寫入資料庫")
    parser.add_argument(
        "--logfile",
        type=str,
        default=None,
        help="選填日誌檔案路徑（支援 {program} 與 {timestamp}，未指定則不寫檔）",
    )
    args = parser.parse_args(argv)

    logger = EvaLogger(program="retire_legacy_roots", logfile_pattern=args.logfile)
    try:
        db_path = Path(args.db) if args.db else load_settings().db_path
        root_codes = [x.strip() for x in args.roots.split(",") if x.strip()]
        retire_roots(db_path, root_codes, apply=bool(args.apply), logger=logger)
        return 0
    except Exception as exc:
        logger.error(f"執行失敗：{exc}")
        return 1
    finally:
        logger.close()


if __name__ == "__main__":
    raise SystemExit(main())
