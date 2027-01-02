#!/usr/bin/env python3
"""將系列（Series）繁體中文對照字典匯入 mv.db 的 series_translations 資料表。"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from eva.core.db import connect_db, ensure_series_translations_table
from eva.core.logger import EvaLogger
from eva.core.settings import load_settings

DEFAULT_JSON_PATH = ROOT_DIR / "scripts" / "data" / "series_translations.json"


def _now_utc8() -> str:
    return datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")


def import_translations(
    db_path: Path,
    json_path: Path,
    *,
    apply: bool,
    logger: EvaLogger,
) -> dict[str, int]:
    """預覽或實際寫入 series_translations 對照表。"""
    if not json_path.is_file():
        raise FileNotFoundError(f"找不到翻譯字典檔：{json_path}")

    raw = json.loads(json_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("翻譯字典格式必須為 JSON 物件")

    entries = [
        (str(k).strip(), str(v).strip())
        for k, v in raw.items()
        if str(k).strip() and str(v).strip()
    ]

    conn = connect_db(db_path, read_only=not apply)
    try:
        table_exists = (
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='series_translations'"
            ).fetchone()
            is not None
        )
        existing: dict[str, str] = {}
        if table_exists:
            existing = {
                str(r[0]): str(r[1])
                for r in conn.execute("SELECT series_name, name_zh FROM series_translations").fetchall()
            }

        added = sum(1 for k, _ in entries if k not in existing)
        updated = sum(1 for k, v in entries if k in existing and existing[k] != v)
        unchanged = len(entries) - added - updated

        if apply:
            now_str = _now_utc8()
            with conn:
                ensure_series_translations_table(conn)
                conn.executemany(
                    """
                    INSERT INTO series_translations (series_name, name_zh, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(series_name) DO UPDATE SET
                        name_zh = excluded.name_zh,
                        updated_at = excluded.updated_at
                    """,
                    [(k, v, now_str) for k, v in entries],
                )

        mode_label = "已套用" if apply else "預覽模式（未寫入）"
        logger.summary(
            f"系列繁體中文對照表匯入完成（{mode_label}）",
            [
                f"資料庫：{db_path}",
                f"來源字典：{json_path}",
                f"總筆數：{len(entries)}",
                f"新增：{added}｜更新：{updated}｜無變動：{unchanged}",
            ],
        )
        return {"total": len(entries), "added": added, "updated": updated, "unchanged": unchanged}
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="import_series_translations",
        description="將系列（Series）繁體中文對照表匯入 mv.db（series_translations）",
    )
    parser.add_argument(
        "--db",
        type=str,
        default="",
        help="指定 mv.db 路徑（預設讀取 EVA_DB_PATH 或 .env）",
    )
    parser.add_argument(
        "--input",
        type=str,
        default=str(DEFAULT_JSON_PATH),
        help="指定翻譯 JSON 檔案路徑（預設：scripts/data/series_translations.json）",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="僅預覽異動筆數，不寫入資料庫")
    mode.add_argument("--apply", action="store_true", help="實際寫入 series_translations 資料表")
    parser.add_argument(
        "--logfile",
        type=str,
        default=None,
        help="選填日誌檔案路徑（支援 {program} 與 {timestamp}，未指定則不寫檔）",
    )
    args = parser.parse_args(argv)

    logger = EvaLogger(program="import_series_translations", logfile_pattern=args.logfile)
    try:
        db_path = Path(args.db) if args.db else load_settings().db_path
        import_translations(db_path, Path(args.input), apply=bool(args.apply), logger=logger)
        return 0
    except Exception as exc:
        logger.error(f"執行失敗：{exc}")
        return 1
    finally:
        logger.close()


if __name__ == "__main__":
    raise SystemExit(main())
