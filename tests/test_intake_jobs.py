"""詳情頁「入庫」與系統維運「搬移任務」永久紀錄（transfer_jobs）自動化測試。"""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from eva.api.server import create_server
from eva.core.db import connect_db, ensure_transfer_jobs_table, mark_stale_transfer_jobs_interrupted, rebuild_all_fts
from eva.core.eva_writer import EvaWriter
from eva.core.logger import EvaLogger
from eva.core.settings import EvaSettings, ExtraRootConfig


def _create_test_schema(conn: sqlite3.Connection) -> None:
    src = connect_db("/vol1/1000/Share/AGY/Eva/data/mv.db", read_only=True)
    try:
        rows = src.execute(
            """
            SELECT type, name, sql FROM sqlite_master
            WHERE sql IS NOT NULL
              AND name NOT LIKE 'sqlite_%'
              AND name NOT LIKE '%_fts_%'
              AND name != 'transfer_jobs'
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


class TestIntakeAndTransferJobs(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "mv.db"
        self.avs_root = self.tmp_dir / "avs"
        self.fc2_root = self.tmp_dir / "fc2"
        self.cover_dir = self.tmp_dir / "covers"
        self.inbox_dir = self.tmp_dir / "inbox"
        for d in (self.avs_root, self.fc2_root, self.cover_dir, self.inbox_dir, self.tmp_dir / "backups"):
            d.mkdir(parents=True, exist_ok=True)
        # 放置佔位檔讓 is_storage_root_mounted() 視為已掛載
        (self.avs_root / ".keep").write_bytes(b"k")
        (self.fc2_root / ".keep").write_bytes(b"k")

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
            aria2_rpc_url="http://127.0.0.1:6800/jsonrpc",
            aria2_rpc_secret="",
            aria2_download_dir="/downloads",
            lite115_mcp_url="http://127.0.0.1:11510/mcp-server",
            lite115_auth_header="",
            lite115_save_dir_id="0",
            extra_roots=[
                ExtraRootConfig(
                    root_code="JCD_FC2",
                    display_name="JCD FC2",
                    nas_linux_path=self.fc2_root,
                    code_prefix="FC2",
                )
            ],
            inbox_dir=self.inbox_dir,
        )

        conn = connect_db(self.db_path)
        _create_test_schema(conn)
        conn.execute(
            """
            INSERT INTO storage_roots (root_code, display_name, nas_linux_path, pool_group, is_active, is_legacy)
            VALUES
                ('JCD_AVS', 'JCD 主庫', ?, 'p1', 1, 0),
                ('JCD_FC2', 'JCD FC2', ?, 'p1', 1, 0),
                ('EVA_COVERS', '本機封面庫', ?, 'cov', 1, 0)
            """,
            (str(self.avs_root), str(self.fc2_root), str(self.cover_dir)),
        )
        with EvaWriter(conn=conn, auto_fts=False) as w:
            self.vid_docm, _ = w.find_or_create_coded_video("DOCM-007", title="人工鎖定標題")
            conn.execute(
                "UPDATE videos SET is_metadata_locked = 1 WHERE video_id = ?", (self.vid_docm,)
            )
            self.vid_fc2, _ = w.find_or_create_coded_video("FC2-PPV-1234567", title="FC2 測試片")
            self.vid_inc, _ = w.find_or_create_coded_video("IPX-999", title="未完成下載")
        rebuild_all_fts(conn)
        conn.commit()
        conn.close()

        static_dir = self.tmp_dir / "dist"
        static_dir.mkdir(exist_ok=True)
        (static_dir / "index.html").write_text("<html></html>", encoding="utf-8")
        self.logger = EvaLogger(program="test-intake", min_level="error")
        self.server = create_server(
            host="127.0.0.1", port=0, settings=self.settings, static_dir=static_dir, logger=self.logger
        )
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.logger.close()
        self._tmp.cleanup()

    def _req(self, method: str, path: str, body: dict | None = None, base: str | None = None) -> tuple[int, dict]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = Request((base or self.base_url) + path, data=data, headers=headers, method=method)
        try:
            with urlopen(req, timeout=10) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except HTTPError as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    def test_directory_intake_to_jcd_avs_cover_and_cleanup(self) -> None:
        # 建立含子目錄、影片、字幕、封面（>=5KB）與雜檔（.torrent/.txt/.url）的下載目錄
        src_dir = self.inbox_dir / "sub" / "DOCM-007_C"
        src_dir.mkdir(parents=True, exist_ok=True)
        (src_dir / "DOCM-007_C.mp4").write_bytes(b"V" * 2048)
        (src_dir / "DOCM-007_C.srt").write_bytes(b"1\n00:00:01,000 --> 00:00:02,000\nhello\n")
        (src_dir / "DOCM-007-cover.jpg").write_bytes(b"\xff\xd8\xff\xe0" + b"J" * 6000)
        (src_dir / "ad.txt").write_bytes(b"spam")
        (src_dir / "site.url").write_bytes(b"[InternetShortcut]")
        (src_dir / "demo.torrent").write_bytes(b"torrent")
        # 混淆番號（DOCM-0070 不應被誤中）
        decoy = self.inbox_dir / "DOCM-0070"
        decoy.mkdir(parents=True, exist_ok=True)
        (decoy / "DOCM-0070.mp4").write_bytes(b"X" * 1024)

        st, prev = self._req("GET", f"/api/videos/{self.vid_docm}/intake-preview")
        self.assertEqual(st, 200)
        self.assertEqual(prev["target_root_code"], "JCD_AVS")
        self.assertEqual(prev["target_dir_rel"], "D/DOCM/DOCM-007")
        self.assertTrue(prev["target_mounted"])
        self.assertEqual(len(prev["candidates"]), 1)
        cand = prev["candidates"][0]
        self.assertEqual(cand["kind"], "directory")
        self.assertEqual(cand["source_rel_path"], "sub/DOCM-007_C")
        self.assertEqual(len(cand["nas_files"]), 2)
        self.assertEqual(len(cand["cover_files"]), 1)
        self.assertEqual(len(cand["junk_files"]), 3)
        self.assertFalse(cand["has_incomplete"])

        st, job = self._req(
            "POST",
            f"/api/videos/{self.vid_docm}/intake",
            {"source_rel_paths": [cand["source_rel_path"]], "cleanup_source": True, "sync": True},
        )
        self.assertEqual(st, 200)
        self.assertEqual(job["status"], "completed")
        self.assertEqual(job["target_root_code"], "JCD_AVS")
        self.assertFalse(src_dir.exists())
        self.assertTrue(self.inbox_dir.exists())  # 絕不刪除 inbox 根目錄
        self.assertTrue(decoy.exists())

        # 驗證實體檔案落點（冷熱分離）
        self.assertTrue((self.avs_root / "D/DOCM/DOCM-007/DOCM-007_C.mp4").is_file())
        self.assertTrue((self.avs_root / "D/DOCM/DOCM-007/DOCM-007_C.srt").is_file())
        self.assertTrue((self.cover_dir / "D/DOCM/DOCM-007/DOCM-007-cover.jpg").is_file())
        self.assertFalse((self.avs_root / "D/DOCM/DOCM-007/DOCM-007-cover.jpg").exists())

        # 驗證 DB：人工鎖定標題未變、有 location_transitions 與 transfer_jobs 永久紀錄
        conn = connect_db(self.db_path, read_only=True)
        try:
            vrow = conn.execute("SELECT title, is_metadata_locked FROM videos WHERE video_id=?", (self.vid_docm,)).fetchone()
            self.assertEqual(vrow["title"], "人工鎖定標題")
            self.assertEqual(vrow["is_metadata_locked"], 1)
            tr_cnt = int(conn.execute("SELECT COUNT(*) FROM location_transitions WHERE video_id=?", (self.vid_docm,)).fetchone()[0])
            self.assertEqual(tr_cnt, 3)  # mp4 + srt + cover
        finally:
            conn.close()

        # 驗證 /api/jobs 查詢與篩選
        st, jobs_res = self._req("GET", "/api/jobs?q=DOCM-007&status=completed&target_root=JCD_AVS")
        self.assertEqual(st, 200)
        self.assertEqual(jobs_res["total"], 1)
        self.assertEqual(jobs_res["items"][0]["job_id"], job["job_id"])
        self.assertEqual(len(jobs_res["items"][0]["files_detail"]), 6)  # 3 moved + 3 skipped junk

    def test_loose_fc2_file_intake_to_jcd_fc2_flat_dir(self) -> None:
        loose_dir = self.inbox_dir / "downloads"
        loose_dir.mkdir(parents=True, exist_ok=True)
        (loose_dir / "FC2-PPV-1234567.mp4").write_bytes(b"F" * 4096)
        (loose_dir / "FC2-PPV-1234567.srt").write_bytes(b"srt")

        st, prev = self._req("GET", f"/api/videos/{self.vid_fc2}/intake-preview")
        self.assertEqual(st, 200)
        self.assertEqual(prev["target_root_code"], "JCD_FC2")
        self.assertEqual(prev["target_dir_rel"], "FC2-PPV-1234567")
        self.assertEqual(len(prev["candidates"]), 1)
        cand = prev["candidates"][0]
        self.assertEqual(cand["kind"], "file")
        self.assertEqual(len(cand["nas_files"]), 2)

        st, job = self._req(
            "POST",
            f"/api/videos/{self.vid_fc2}/intake",
            {"source_rel_paths": [cand["source_rel_path"]], "cleanup_source": True, "sync": True},
        )
        self.assertEqual(st, 200)
        self.assertEqual(job["status"], "completed")
        self.assertTrue((self.fc2_root / "FC2-PPV-1234567/FC2-PPV-1234567.mp4").is_file())
        self.assertTrue((self.fc2_root / "FC2-PPV-1234567/FC2-PPV-1234567.srt").is_file())
        self.assertFalse(loose_dir.exists())  # 已搬空父層被清理
        self.assertTrue(self.inbox_dir.exists())

    def test_incomplete_aria2_blocked_and_readonly_403(self) -> None:
        inc_dir = self.inbox_dir / "IPX-999"
        inc_dir.mkdir(parents=True, exist_ok=True)
        (inc_dir / "IPX-999.mp4").write_bytes(b"A" * 1024)
        (inc_dir / "IPX-999.mp4.aria2").write_bytes(b"aria2")

        st, prev = self._req("GET", f"/api/videos/{self.vid_inc}/intake-preview")
        self.assertEqual(st, 200)
        self.assertEqual(len(prev["candidates"]), 1)
        self.assertTrue(prev["candidates"][0]["has_incomplete"])

        st, err = self._req(
            "POST",
            f"/api/videos/{self.vid_inc}/intake",
            {"source_rel_paths": ["IPX-999"], "cleanup_source": True, "sync": True},
        )
        self.assertEqual(st, 400)
        self.assertIn("未完成", err["error"])

        # 啟動唯讀伺服器驗證全部入庫／搬移任務端點回傳 403
        ro_srv = create_server(
            host="127.0.0.1",
            port=0,
            settings=self.settings,
            static_dir=self.tmp_dir / "dist",
            logger=self.logger,
            readonly=True,
        )
        ro_base = f"http://127.0.0.1:{ro_srv.server_port}"
        threading.Thread(target=ro_srv.serve_forever, daemon=True).start()
        try:
            self.assertEqual(self._req("GET", f"/api/videos/{self.vid_docm}/intake-preview", base=ro_base)[0], 403)
            self.assertEqual(self._req("POST", f"/api/videos/{self.vid_docm}/intake", {"source_rel_paths": ["x"]}, base=ro_base)[0], 403)
            self.assertEqual(self._req("GET", "/api/jobs", base=ro_base)[0], 403)
            self.assertEqual(self._req("GET", "/api/jobs/1", base=ro_base)[0], 403)
        finally:
            ro_srv.shutdown()
            ro_srv.server_close()

    def test_stale_transfer_jobs_marked_interrupted(self) -> None:
        conn = connect_db(self.db_path)
        try:
            ensure_transfer_jobs_table(conn)
            conn.execute(
                """
                INSERT INTO transfer_jobs (
                    job_type, video_id, canonical_code, source_paths_json,
                    target_root_code, target_dir_rel, status, phase, created_at
                ) VALUES ('intake', ?, 'DOCM-007', '["DOCM-007"]', 'JCD_AVS', 'D/DOCM/DOCM-007', 'running', '跨池複製中', '2027-01-02 10:00:00')
                """,
                (self.vid_docm,),
            )
            conn.commit()
            changed = mark_stale_transfer_jobs_interrupted(conn, "2027-01-02 11:00:00")
            self.assertEqual(changed, 1)
            row = conn.execute("SELECT status, phase, error_message FROM transfer_jobs LIMIT 1").fetchone()
            self.assertEqual(row["status"], "interrupted")
            self.assertEqual(row["phase"], "已中斷")
            self.assertIn("重啟中斷", row["error_message"])
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
