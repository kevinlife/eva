"""系列（Series）免費自動翻譯服務、CLI 補洞指令與 Web API 端點單元測試。"""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from eva.api.server import create_server
from eva.core.db import connect_db, ensure_series_translations_table
from eva.core.eva_writer import EvaWriter
from eva.core.logger import EvaLogger
from eva.core.settings import EvaSettings
from eva.services.translator import (
    _google_request,
    count_untranslated_series,
    translate_missing_series,
    translate_texts_zh_tw,
)


def _create_test_schema(conn: sqlite3.Connection) -> None:
    src = connect_db("/vol1/1000/Share/AGY/Eva/data/mv.db", read_only=True)
    try:
        rows = src.execute(
            """
            SELECT type, name, sql FROM sqlite_master
            WHERE sql IS NOT NULL
              AND name NOT LIKE 'sqlite_%'
              AND name NOT LIKE '%_fts_%'
              AND name NOT IN ('transfer_jobs', 'media_streams', 'series_translations')
            ORDER BY CASE type
                WHEN 'table' THEN 0
                WHEN 'index' THEN 1
                WHEN 'view' THEN 2
                ELSE 3
            END, rowid
            """
        ).fetchall()
    finally:
        src.close()
    for r in rows:
        conn.execute(r["sql"])
    conn.commit()


class TestTranslator(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "mv.db"
        self.avs_root = self.tmp_dir / "avs"
        self.cover_dir = self.tmp_dir / "covers"
        self.avs_root.mkdir(parents=True, exist_ok=True)
        self.cover_dir.mkdir(parents=True, exist_ok=True)

        conn = connect_db(self.db_path)
        _create_test_schema(conn)
        # 刻意先建立不含 provider 欄位的舊表結構，驗證自動遷移相容性
        conn.execute(
            """
            CREATE TABLE series_translations (
                series_name TEXT PRIMARY KEY,
                name_zh     TEXT NOT NULL,
                updated_at  TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            INSERT INTO series_translations (series_name, name_zh, updated_at)
            VALUES ('脅迫スイートルーム', '脅迫套房（人工）', '2027-01-01 00:00:00')
            """
        )
        with EvaWriter(conn=conn, auto_fts=False) as w:
            w.find_or_create_coded_video("TEST-001", title="已翻譯系列作品", series="脅迫スイートルーム")
            w.find_or_create_coded_video("TEST-002", title="新系列 A", series="いいなり温泉旅行")
            w.find_or_create_coded_video("TEST-003", title="新系列 B", series="緊縛調教妻")
        conn.commit()
        conn.close()

        self.settings = EvaSettings(
            env_file=None,
            db_path=self.db_path,
            backup_dir=self.tmp_dir / "backups",
            avs_root=self.avs_root,
            avs_smb_unc=r"\\nas\JCD\AVS",
            avs_macos_smb="smb://nas/JCD/AVS",
            cover_dir=self.cover_dir,
            thumb_cache_dir=self.cover_dir / ".thumbs",
            dedup_quarantine_dir=self.tmp_dir / "quarantine",
            scan_alpha_only=True,
            busy_timeout_ms=5000,
            jav_pilot_base_url="http://127.0.0.1:8766",
            jav_pilot_env_path=None,
            jav_pilot_username="",
            jav_pilot_password="",
            dl_env_path=None,
            mcp_config_path=None,
            aria2_rpc_url="",
            aria2_rpc_secret="",
            aria2_download_dir="/downloads",
            lite115_mcp_url="",
            lite115_auth_header="",
            lite115_save_dir_id="0",
            auto_translate_series=True,
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_google_batch_and_mismatch_fallback(self) -> None:
        # 正常批次（Google 回傳 list[list[str]]）
        def fake_batch_ok(url: str) -> str:
            return json.dumps([["溫泉旅行", "ja"], ["緊縛調教妻", "ja"]])

        res = _google_request(["いいなり温泉旅行", "緊縛調教妻"], fetch_fn=fake_batch_ok)
        self.assertEqual(res["いいなり温泉旅行"], "溫泉旅行")
        self.assertEqual(res["緊縛調教妻"], "緊縛調教妻")

        # 回傳筆數不符 -> 自動退回逐筆查詢防止錯位
        calls: list[str] = []

        def fake_mismatch(url: str) -> str:
            calls.append(url)
            if url.count("q=") > 1:
                return json.dumps([["只有一筆"]])
            if "%E3%81%84" in url:
                return json.dumps(["溫泉旅行-單筆"])
            return json.dumps(["緊縛調教妻-單筆"])

        res2 = _google_request(["いいなり温泉旅行", "緊縛調教妻"], fetch_fn=fake_mismatch)
        self.assertEqual(len(calls), 3)
        self.assertEqual(res2["いいなり温泉旅行"], "溫泉旅行-單筆")
        self.assertEqual(res2["緊縛調教妻"], "緊縛調教妻-單筆")

    def test_mymemory_fallback(self) -> None:
        def fake_fetch(url: str) -> str:
            if "clients5.google.com" in url:
                # 批次時回傳 1 筆觸發逐筆重試；單筆查詢 A 成功、B 失敗 -> B 應 fallback MyMemory
                if url.count("q=") == 1 and "%E3%81%84" in url:
                    return json.dumps(["系列A翻譯"])
                if url.count("q=") == 1:
                    return json.dumps([])
                return json.dumps(["系列A翻譯"])
            if "api.mymemory.translated.net" in url:
                return json.dumps(
                    {
                        "responseStatus": 200,
                        "responseData": {"translatedText": "緊縛調教妻（MM）"},
                    }
                )
            raise RuntimeError("unexpected url")

        res = translate_texts_zh_tw(["いいなり温泉旅行", "緊縛調教妻"], fetch_fn=fake_fetch)
        self.assertEqual(res["いいなり温泉旅行"], ("系列A翻譯", "google"))
        self.assertEqual(res["緊縛調教妻"], ("緊縛調教妻（MM）", "mymemory"))

    def test_translate_missing_series_preserves_manual_and_migrates_provider(self) -> None:
        def fake_translator(names):
            return {
                "脅迫スイートルーム": ("不該覆蓋的人工翻譯", "google"),
                "いいなり温泉旅行": ("百依百順溫泉旅行", "google"),
                "緊縛調教妻": ("緊縛調教妻-繁中", "mymemory"),
            }

        # 先 dry-run：不寫入、不呼叫 translator
        dry = translate_missing_series(self.db_path, dry_run=True)
        self.assertEqual(dry["missing_total"], 2)
        self.assertEqual(dry["attempted"], 2)
        self.assertEqual(dry["translated"], 0)

        # 正式套用
        res = translate_missing_series(
            self.db_path,
            candidate_names=["脅迫スイートルーム", "いいなり温泉旅行", "緊縛調教妻"],
            dry_run=False,
            translator_fn=fake_translator,
        )
        self.assertEqual(res["translated"], 2)
        self.assertEqual(res["failed"], 0)

        conn = connect_db(self.db_path, read_only=True)
        try:
            self.assertEqual(count_untranslated_series(conn), 0)
            rows = {
                str(r["series_name"]): (str(r["name_zh"]), str(r["provider"]))
                for r in conn.execute(
                    "SELECT series_name, name_zh, provider FROM series_translations"
                ).fetchall()
            }
        finally:
            conn.close()

        # 人工翻譯未被覆蓋且自動遷移預設為 manual
        self.assertEqual(rows["脅迫スイートルーム"], ("脅迫套房（人工）", "manual"))
        self.assertEqual(rows["いいなり温泉旅行"], ("百依百順溫泉旅行", "google"))
        self.assertEqual(rows["緊縛調教妻"], ("緊縛調教妻-繁中", "mymemory"))

        # 網路例外容錯：不拋出例外
        def broken_translator(names):
            raise ConnectionError("network down")

        err_res = translate_missing_series(
            self.db_path,
            candidate_names=["全新離線系列"],
            dry_run=False,
            translator_fn=broken_translator,
        )
        self.assertEqual(err_res["translated"], 0)
        self.assertEqual(err_res["failed"], 1)

    def test_api_endpoint_and_readonly_403(self) -> None:
        static_dir = self.tmp_dir / "dist"
        static_dir.mkdir(exist_ok=True)
        (static_dir / "index.html").write_text("<html></html>", encoding="utf-8")
        logger = EvaLogger(program="test-translator", min_level="error")

        srv = create_server(
            host="127.0.0.1", port=0, settings=self.settings, static_dir=static_dir, logger=logger
        )
        base = f"http://127.0.0.1:{srv.server_port}"
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with patch(
                "eva.services.translator.translate_texts_zh_tw",
                return_value={
                    "いいなり温泉旅行": ("百依百順溫泉旅行", "google"),
                    "緊縛調教妻": ("緊縛調教妻", "google"),
                },
            ):
                # 總覽計數應包含 untranslated_series = 2
                with urlopen(f"{base}/api/stats/overview", timeout=5) as r:
                    ov = json.loads(r.read().decode("utf-8"))
                self.assertEqual(ov["counts"]["untranslated_series"], 2)

                req = Request(
                    f"{base}/api/ops/series/translate",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urlopen(req, timeout=5) as r:
                    self.assertEqual(r.status, 200)
                    body = json.loads(r.read().decode("utf-8"))
                self.assertEqual(body["translated"], 2)
                self.assertEqual(body["remaining_untranslated"], 0)
        finally:
            srv.shutdown()
            srv.server_close()

        # 唯讀模式強制 403
        ro_srv = create_server(
            host="127.0.0.1",
            port=0,
            settings=self.settings,
            static_dir=static_dir,
            logger=logger,
            readonly=True,
        )
        ro_base = f"http://127.0.0.1:{ro_srv.server_port}"
        threading.Thread(target=ro_srv.serve_forever, daemon=True).start()
        try:
            req = Request(
                f"{ro_base}/api/ops/series/translate",
                data=b"{}",
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(HTTPError) as ctx:
                urlopen(req, timeout=5)
            self.assertEqual(ctx.exception.code, 403)
        finally:
            ro_srv.shutdown()
            ro_srv.server_close()

    def test_cli_translate_series_help_no_logfile_dir(self) -> None:
        log_dir = self.tmp_dir / "should_not_exist"
        log_path = log_dir / "test.log"
        proc = subprocess.run(
            [
                sys.executable,
                "eva_cli.py",
                "translate-series",
                "--logfile",
                str(log_path),
                "--help",
            ],
            capture_output=True,
            text=True,
            cwd=str(Path(__file__).resolve().parent.parent),
            check=False,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertIn("翻譯", proc.stdout)
        self.assertFalse(log_dir.exists())


if __name__ == "__main__":
    unittest.main()
