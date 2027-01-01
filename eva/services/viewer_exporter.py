"""匯出「小姐姐狂想曲」獨立唯讀精簡查詢包（eva-viewer/）。

目的：部署至另一台純查詢主機時，僅攜帶最小純標準庫程式碼（不含爬蟲、掃描、去重、
下載器、寫入 SDK 或任何敏感憑證）、編譯後前端靜態檔與（選配）乾淨無 WAL 的 mv.db 快照。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import sqlite3
from typing import TYPE_CHECKING

from eva.core.db import backup_db
from eva.core.settings import PROJECT_ROOT

if TYPE_CHECKING:
    from eva.core.logger import EvaLogger
    from eva.core.settings import EvaSettings

# 純唯讀查詢伺服器真正需要的最小 Python 檔案清單（全標準庫，零外部相依）
VIEWER_PYTHON_FILES: tuple[str, ...] = (
    "eva/__init__.py",
    "eva/core/__init__.py",
    "eva/core/db.py",
    "eva/core/logger.py",
    "eva/core/normalizer.py",
    "eva/core/path_resolver.py",
    "eva/core/settings.py",
    "eva/services/__init__.py",
    "eva/services/thumbs.py",
    "eva/api/__init__.py",
    "eva/api/service.py",
    "eva/api/server.py",
    "eva/web/__init__.py",
    "eva/web/server.py",
)

VIEWER_ENTRY_SCRIPT = '''#!/usr/bin/env python3
"""「小姐姐狂想曲」獨立唯讀查詢伺服器啟動入口（零外部相依）。"""

from __future__ import annotations

import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from eva.web.server import main as web_main

if __name__ == "__main__":
    os.environ.setdefault("EVA_READONLY", "true")
    os.environ.setdefault("EVA_DB_PATH", str(BASE_DIR / "data" / "mv.db"))
    os.environ.setdefault("EVA_THUMB_CACHE_DIR", str(BASE_DIR / "data" / "thumbs"))
    argv = list(sys.argv[1:])
    if "--readonly" not in argv:
        argv.insert(0, "--readonly")
    if "--static-dir" not in argv and (BASE_DIR / "dist" / "index.html").is_file():
        argv.extend(["--static-dir", str(BASE_DIR / "dist")])
    raise SystemExit(web_main(argv))
'''

VIEWER_ENV_EXAMPLE = """# 「小姐姐狂想曲」唯讀查詢節點環境設定（無任何敏感憑證）
EVA_READONLY=true
EVA_HOST=0.0.0.0
EVA_PORT=8788
EVA_DB_PATH=./data/mv.db
EVA_COVER_DIR=./data/covers
EVA_THUMB_CACHE_DIR=./data/thumbs
"""


@dataclass
class ExportViewerReport:
    output_dir: str
    code_files: int = 0
    code_bytes: int = 0
    copied_dist: bool = False
    db_exported: bool = False
    db_size_bytes: int = 0


def _compact_viewer_db(db_path: Path) -> int:
    """清理查詢節點不需要的原始爬蟲 JSON 與錯誤日誌並執行 VACUUM 瘦身。"""
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("UPDATE video_sources SET raw_json = NULL WHERE raw_json IS NOT NULL")
        conn.execute("DELETE FROM ingestion_errors")
        conn.commit()
        conn.execute("VACUUM")
    finally:
        conn.close()
    return db_path.stat().st_size


def run_export_viewer(
    settings: EvaSettings,
    logger: EvaLogger,
    *,
    output_dir: Path,
    with_db: bool = False,
    compact_db: bool = False,
    dist_dir: Path | None = None,
) -> ExportViewerReport:
    """建立極簡唯讀查詢部署目錄（eva-viewer/）。"""
    out = output_dir.expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    rep = ExportViewerReport(output_dir=str(out))

    # 1. 僅複製純查詢所需的最小 Python 檔案
    for rel in VIEWER_PYTHON_FILES:
        src = PROJECT_ROOT / rel
        if not src.is_file():
            raise FileNotFoundError(f"找不到必要的唯讀執行檔：{src}")
        dst = out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        rep.code_files += 1
        rep.code_bytes += dst.stat().st_size

    entry = out / "viewer_server.py"
    entry.write_text(VIEWER_ENTRY_SCRIPT, encoding="utf-8")
    entry.chmod(0o755)
    rep.code_files += 1
    rep.code_bytes += entry.stat().st_size

    (out / ".env.example").write_text(VIEWER_ENV_EXAMPLE, encoding="utf-8")

    # 2. 複製編譯後前端靜態檔（若存在）
    src_dist = (dist_dir or (PROJECT_ROOT / "web-react" / "dist")).resolve()
    if (src_dist / "index.html").is_file():
        dst_dist = out / "dist"
        if dst_dist.exists():
            shutil.rmtree(dst_dist)
        shutil.copytree(src_dist, dst_dist)
        rep.copied_dist = True
    else:
        logger.warning(f"未找到已編譯的前端靜態檔（{src_dist}），僅匯出後端精簡程式碼。")

    # 3. 選配建立無 WAL 的乾淨 SQLite Online Backup 快照
    data_dir = out / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    if with_db:
        dst_db = data_dir / "mv.db"
        logger.info(f"正在建立乾淨 SQLite 唯讀快照：{dst_db}")
        rep.db_size_bytes = backup_db(settings.db_path, dst_db)
        if compact_db:
            logger.info("正在精簡 raw_json 與執行 VACUUM 瘦身...")
            rep.db_size_bytes = _compact_viewer_db(dst_db)
        rep.db_exported = True

    details = [
        f"輸出目錄：{out}",
        f"精簡 Python 檔：{rep.code_files} 支（總計 {rep.code_bytes / 1024:.1f} KB）",
        f"前端 dist/：{'已納入' if rep.copied_dist else '尚未編譯（略過）'}",
    ]
    if rep.db_exported:
        details.append(f"唯讀資料庫快照：data/mv.db（{rep.db_size_bytes / (1024 * 1024):.1f} MB）")
    details.append("啟動指令：python3 viewer_server.py --port 8788")
    logger.summary("唯讀精簡查詢包（eva-viewer）匯出完成", details)
    return rep
