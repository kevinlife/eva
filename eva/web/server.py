"""「小姐姐狂想曲」Web 伺服器命令列入口（python3 -m eva.web.server）。"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

from eva.api.server import create_server
from eva.core.logger import EvaLogger
from eva.core.settings import load_settings


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="eva-web",
        description="啟動「小姐姐狂想曲」影片查詢系統 Web 與 REST API 伺服器（零外部依賴）。",
    )
    parser.add_argument(
        "--host",
        type=str,
        default=os.environ.get("EVA_HOST", "0.0.0.0"),
        help="監聽位址（預設：0.0.0.0，或透過 EVA_HOST 環境變數指定）。",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("EVA_PORT", "8787")),
        help="監聽埠號（預設：8787，或透過 EVA_PORT 環境變數指定）。",
    )
    parser.add_argument(
        "--static-dir",
        type=Path,
        default=None,
        help="自訂前端靜態檔案目錄（預設優先讀取 web-react/dist，其次 web）。",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="指定 .env 設定檔路徑（預設自動搜尋專案目錄 .env 或 /vol1/1000/Share/_env/Eva.dev.env）。",
    )
    parser.add_argument(
        "--logfile",
        type=str,
        default=None,
        help="選配日誌檔路徑（支援 {program} 與 {timestamp}，未指定時不寫檔；--help 時絕不建立目錄）。",
    )
    parser.add_argument(
        "--log-level",
        choices=("debug", "info", "warning", "error"),
        default="info",
        help="日誌輸出等級（預設：info）。",
    )
    parser.add_argument(
        "--readonly",
        action="store_true",
        help="啟用唯讀查詢模式（隱藏管理 UI，停用寫入／轉正／掃描／備份 API；亦可設 EVA_READONLY=true）。",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    # 先完成 parse_args，確保 --help 絕不建立日誌目錄或檔案
    args = parser.parse_args(argv)

    logger = EvaLogger(
        program="eva-web",
        min_level=args.log_level,
        logfile_pattern=args.logfile,
    )
    try:
        settings = load_settings(args.env_file)
        settings.register_secrets(logger)
        is_readonly = True if args.readonly else settings.readonly
        server = create_server(
            host=args.host,
            port=args.port,
            settings=settings,
            static_dir=args.static_dir,
            logger=logger,
            readonly=is_readonly,
        )
        logger.summary(
            "「小姐姐狂想曲」Web 伺服器啟動完成",
            [
                f"監聽位址：http://{args.host}:{args.port}",
                f"模式：{'唯讀查詢模式 (readonly)' if is_readonly else '完整管理模式 (read-write)'}",
                f"資料庫：{settings.db_path}",
                f"封面根目錄：{settings.cover_dir}",
                f"縮圖快取：{settings.thumb_cache_dir}",
                f"前端靜態目錄：{server.static_dir}",
            ],
        )
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            logger.info("收到中止訊號，正在優雅關閉伺服器...")
        finally:
            server.server_close()
        return 0
    except Exception as exc:
        logger.error(f"伺服器啟動失敗：{type(exc).__name__}: {exc}")
        return 1
    finally:
        logger.close()


if __name__ == "__main__":
    sys.exit(main())
