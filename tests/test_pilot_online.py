"""系統維運「線上查詢」（JAV-Pilot）與背景匯入 DB 自動化測試。"""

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
from eva.core.db import connect_db, rebuild_all_fts
from eva.core.eva_writer import EvaWriter
from eva.core.logger import EvaLogger
from eva.core.settings import EvaSettings
from eva.services.pilot_online import _validate_public_http_url
from eva.sources.base import EnrichResult, ParsedMagnet, ParsedMetadata


class _FakePilotSource:
    def __init__(self, _settings: EvaSettings) -> None:
        self.fetch_calls: list[str] = []

    def __enter__(self) -> _FakePilotSource:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def fetch_by_code(self, code: str, *, fetch_magnets: bool = True) -> EnrichResult | None:
        self.fetch_calls.append(code)
        c = code.upper()
        if c == "MISS-000":
            return None
        if c == "FC2-PPV-4692253":
            return EnrichResult(
                metadata=ParsedMetadata(
                    source="javbus",
                    raw_code="FC2-PPV-4692253",
                    title="FC2 線上測試片",
                    release_date="2026-12-28",
                    actors=["素人"],
                    cover_url="https://fc2db.net/images/4692253.webp",
                ),
                magnets=[
                    ParsedMagnet(
                        info_hash="f" * 40,
                        magnet_uri="magnet:?xt=urn:btih:" + "f" * 40 + "&dn=FC2-PPV-4692253",
                        dn="FC2-PPV-4692253",
                        size_text="4.2 GB",
                        size_bytes=4_500_000_000,
                        is_4k=0,
                        is_ltx=0,
                        has_ch_sub=0,
                        is_uncensored=1,
                    )
                ] if fetch_magnets else [],
            )
        return EnrichResult(
            metadata=ParsedMetadata(
                source="javbus",
                raw_code=c,
                title=f"線上標題 {c}",
                release_date="2027-01-01",
                actors=["河北彩花"],
                rating=4.5,
                votes=120,
                cover_url=f"https://c0.jdbstatic.com/thumbs/ab/{c}.jpg",
            ),
            magnets=[
                ParsedMagnet(
                    info_hash="1" * 40,
                    magnet_uri="magnet:?xt=urn:btih:" + "1" * 40 + f"&dn={c}_C_LTX",
                    dn=f"{c}_C_LTX",
                    size_text="8.0 GB",
                    size_bytes=8_500_000_000,
                    is_4k=0,
                    is_ltx=1,
                    has_ch_sub=1,
                    is_uncensored=1,
                )
            ] if fetch_magnets else [],
        )

    def _call(self, path: str, method: str = "GET", payload: dict | None = None, timeout: int = 30) -> dict:
        if "period=daily" in path and "board=javdb" in path:
            return {
                "items": [
                    {
                        "code": "NEW-D1",
                        "title": "日榜第一",
                        "subtitle": "演員A",
                        "release_date": "2027-01-05",
                        "rating": 4.6,
                        "votes": 100,
                        "cover": "https://c0.jdbstatic.com/thumbs/11/NEW-D1.jpg",
                        "detail_url": "https://javdb.com/v/11",
                    },
                    {
                        "code": "STK-001",
                        "title": "在庫重複作品",
                        "release_date": "2027-01-02",
                        "votes": 50,
                    },
                ]
            }
        if "board=fanza" in path:
            return {
                "items": [
                    {
                        "code": "NEW-D1",
                        "title": "跨榜重複",
                        "release_date": "2027-01-05",
                        "votes": 90,
                    },
                    {
                        "code": "FAN-001",
                        "title": "FANZA 榜單作品",
                        "subtitle": "演員B、演員C",
                        "release_date": "2027-01-04",
                        "rating": 4.8,
                        "votes": 200,
                        "cover": "https://awsimgsrc.dmm.co.jp/pics_dig/digital/video/fan001/fan001pl.jpg",
                        "detail_url": "https://video.dmm.co.jp/av/content/?id=fan001",
                    },
                ]
            }
        return {
            "items": [
                {
                    "code": "HOT-W1",
                    "title": "週榜第一",
                    "subtitle": "演員D",
                    "release_date": "2026-12-25",
                    "rating": 4.9,
                    "votes": 500,
                    "cover": "https://c0.jdbstatic.com/thumbs/22/HOT-W1.jpg",
                }
            ]
        }

    def _run_search(self, query: str, **kwargs) -> dict:
        if kwargs.get("search_kind") == "code":
            c = query.upper()
            return {
                "results": [
                    {
                        "code": c,
                        "canonical_code": c,
                        "title": f"綜合標題 {c}",
                        "release_date": "2026-12-04",
                        "actors": ["白石るな"],
                        "sources": [
                            {
                                "source_id": "javbus",
                                "title": f"JavBus 標題 {c}",
                                "release_date": "2026-12-04",
                                "detail_url": f"https://www.javbus.com/{c}",
                                "images": [{"url": f"https://www.javbus.com/pics/cover/{c}.jpg"}],
                                "details": {
                                    "makers": [{"label": "IDEA POCKET"}],
                                    "directors": [{"label": "三島六三郎"}],
                                    "series": [{"label": "測試系列"}],
                                    "actors": [{"label": "白石るな"}],
                                },
                            },
                            {
                                "source_id": "javdb",
                                "title": f"JavDB 標題 {c}",
                                "release_date": "2026-12-09",
                                "detail_url": f"https://javdb.com/v/{c}",
                                "images": [{"url": f"https://c0.jdbstatic.com/thumbs/ab/{c}.jpg"}],
                                "details": {
                                    "rating": {"value": 4.42, "votes": 180},
                                },
                            },
                        ],
                    }
                ],
                "errors": {},
                "can_continue": False,
                "continuation_token": None,
            }
        return {
            "results": [
                {
                    "code": "ACT-001",
                    "canonical_code": "ACT-001",
                    "title": f"{query} 作品一",
                    "release_date": "2027-01-01",
                    "actors": [{"name": query}],
                },
                {
                    "code": "LOCK-001",
                    "canonical_code": "LOCK-001",
                    "title": "爬蟲不應覆蓋鎖定標題",
                    "release_date": "2026-12-20",
                    "actors": [{"name": query}],
                },
            ],
            "errors": {},
            "can_continue": False,
            "continuation_token": None,
        }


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


class TestPilotOnline(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "mv.db"
        self.avs_root = self.tmp_dir / "avs"
        self.cover_dir = self.tmp_dir / "covers"
        self.avs_root.mkdir(parents=True, exist_ok=True)
        self.cover_dir.mkdir(parents=True, exist_ok=True)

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
            jav_pilot_username="u",
            jav_pilot_password="p",
            dl_env_path=None,
            mcp_config_path=None,
            aria2_rpc_url="",
            aria2_rpc_secret="",
            aria2_download_dir="/downloads",
            lite115_mcp_url="",
            lite115_auth_header="",
            lite115_save_dir_id="0",
        )

        conn = connect_db(self.db_path)
        _create_test_schema(conn)
        conn.execute(
            """
            INSERT INTO storage_roots (root_code, display_name, nas_linux_path, pool_group, is_active, is_legacy)
            VALUES
                ('JCD_AVS', 'JCD 主庫', ?, 'p1', 1, 0),
                ('EVA_COVERS', '本機封面庫', ?, 'cov', 1, 0)
            """,
            (str(self.avs_root), str(self.cover_dir)),
        )
        with EvaWriter(conn=conn, auto_fts=False) as w:
            jcd_rid = int(conn.execute("SELECT root_id FROM storage_roots WHERE root_code='JCD_AVS'").fetchone()[0])
            self.vid_stock, _ = w.find_or_create_coded_video("STK-001", title="在庫作品")
            w.upsert_media_file_and_location(
                video_id=self.vid_stock,
                storage_root_id=jcd_rid,
                relative_path="S/STK/STK-001/STK-001.mp4",
                size_bytes=1000,
                is_primary=1,
            )
            self.vid_locked, _ = w.find_or_create_coded_video("LOCK-001", title="人工保護原標題")
            conn.execute("UPDATE videos SET is_metadata_locked = 1 WHERE video_id=?", (self.vid_locked,))
        rebuild_all_fts(conn)
        conn.commit()
        conn.close()

        static_dir = self.tmp_dir / "dist"
        static_dir.mkdir(exist_ok=True)
        (static_dir / "index.html").write_text("<html></html>", encoding="utf-8")
        self.logger = EvaLogger(program="test-pilot", min_level="error")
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
            with urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except HTTPError as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    def test_code_search_status_and_actor_import_with_lock_and_cover(self) -> None:
        svc = self.server.service
        res_code = svc.pilot_search(
            mode="code",
            query="NEW-001, STK-001, LOCK-001, FC2-PPV-4692253, MISS-000",
            source_factory=_FakePilotSource,
        )
        by_code = {it["canonical_code"]: it for it in res_code["items"]}
        self.assertEqual(by_code["NEW-001"]["db_status"], "new")
        self.assertTrue(by_code["NEW-001"]["has_ltx"])
        self.assertTrue(by_code["NEW-001"]["cover_url"].startswith("https://c0.jdbstatic.com/covers/"))
        self.assertEqual(by_code["STK-001"]["db_status"], "in_stock")
        self.assertEqual(by_code["LOCK-001"]["db_status"], "in_db")
        self.assertTrue(by_code["LOCK-001"]["existing_is_locked"])
        self.assertEqual(by_code["FC2-PPV-4692253"]["db_status"], "new")
        self.assertTrue(any("MISS-000" in e for e in res_code["errors"]))

        # 演員模式快速預覽（magnets_loaded=False）
        res_actor = svc.pilot_search(
            mode="actor",
            query="河北彩花",
            limit=10,
            source_factory=_FakePilotSource,
        )
        self.assertEqual(res_actor["total"], 2)
        self.assertFalse(res_actor["items"][0]["magnets_loaded"])

        def _fake_cover_dl(_client, _url: str, dst: Path) -> tuple[bool, int, str]:
            dst.parent.mkdir(parents=True, exist_ok=True)
            data = b"\xff\xd8\xff\xe0" + b"C" * 8000
            dst.write_bytes(data)
            return True, len(data), "jpeg ok"

        task = svc.pilot_start_import(
            items=res_actor["items"],
            download_cover=True,
            sync=True,
            source_factory=_FakePilotSource,
            cover_downloader=_fake_cover_dl,
        )
        self.assertEqual(task["status"], "completed")
        self.assertEqual(task["created_count"], 1)
        self.assertEqual(task["updated_count"], 1)
        self.assertEqual(task["failed_count"], 0)
        self.assertEqual(task["magnets_total"], 2)
        self.assertEqual(task["covers_downloaded"], 2)

        # 驗證 HTTP 查詢任務進度端點與未知 ID 404
        st, got = self._req("GET", f"/api/pilot/import/{task['task_id']}")
        self.assertEqual(st, 200)
        self.assertEqual(got["task_id"], task["task_id"])
        self.assertEqual(self._req("GET", "/api/pilot/import/not_exists_id")[0], 404)

        # 驗證鎖定標題未被覆蓋、新封面存入 EVA_COVERS、寫入 ingestion_runs
        conn = connect_db(self.db_path, read_only=True)
        try:
            lock_row = conn.execute("SELECT title FROM videos WHERE video_id=?", (self.vid_locked,)).fetchone()
            self.assertEqual(lock_row["title"], "人工保護原標題")
            act_row = conn.execute("SELECT video_id, title FROM videos WHERE canonical_code='ACT-001'").fetchone()
            self.assertIsNotNone(act_row)
            self.assertEqual(act_row["title"], "線上標題 ACT-001")
            run_cnt = int(
                conn.execute("SELECT COUNT(*) FROM ingestion_runs WHERE runner_type='web_pilot_import'").fetchone()[0]
            )
            self.assertEqual(run_cnt, 1)
        finally:
            conn.close()
        self.assertTrue((self.cover_dir / "A/ACT/ACT-001/ACT-001-cover.jpg").is_file())

    def test_ssrf_guard_and_readonly_403(self) -> None:
        for bad_url in (
            "file:///etc/passwd",
            "http://127.0.0.1:8766/secret.jpg",
            "http://localhost/test.jpg",
            "http://192.168.11.90/a.jpg",
            "http://10.0.0.1/a.jpg",
            "http://169.254.169.254/latest/meta-data/",
        ):
            with self.assertRaises(ValueError):
                _validate_public_http_url(bad_url)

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
            self.assertEqual(self._req("POST", "/api/pilot/search", {"mode": "code", "query": "ABP-001"}, base=ro_base)[0], 403)
            self.assertEqual(self._req("POST", "/api/pilot/import", {"items": []}, base=ro_base)[0], 403)
            self.assertEqual(self._req("GET", "/api/pilot/import/imp_123", base=ro_base)[0], 403)
            self.assertEqual(self._req("GET", "/api/pilot/cover-proxy?url=https://example.com/a.jpg", base=ro_base)[0], 403)
            self.assertEqual(self._req("POST", "/api/pilot/metadata-lookup", {"code": "IDPC-021"}, base=ro_base)[0], 403)
        finally:
            ro_srv.shutdown()
            ro_srv.server_close()

    def test_metadata_lookup_plan_a_and_rankings_modes(self) -> None:
        svc = self.server.service
        meta_res = svc.pilot_metadata_lookup(code="IDPC-021", source_factory=_FakePilotSource)
        self.assertEqual(meta_res["total"], 3)
        labels = [c["source_label"] for c in meta_res["candidates"]]
        self.assertEqual(labels, ["綜合最佳", "JavBus", "JavDB"])
        merged = meta_res["candidates"][0]
        self.assertEqual(merged["maker"], "IDEA POCKET")
        self.assertEqual(merged["director"], "三島六三郎")
        self.assertEqual(merged["series"], "測試系列")
        self.assertEqual(merged["actors"], ["白石るな"])
        self.assertAlmostEqual(merged["rating"], 4.42)
        self.assertTrue(meta_res["candidates"][2]["cover_url"].startswith("https://c0.jdbstatic.com/covers/"))

        new_res = svc.pilot_search(mode="topnew", query="", limit=10, source_factory=_FakePilotSource)
        new_codes = [it["canonical_code"] for it in new_res["items"]]
        self.assertEqual(new_codes, ["NEW-D1", "STK-001", "FAN-001"])
        by_new = {it["canonical_code"]: it for it in new_res["items"]}
        self.assertEqual(by_new["NEW-D1"]["db_status"], "new")
        self.assertTrue(by_new["NEW-D1"]["cover_url"].startswith("https://c0.jdbstatic.com/covers/"))
        self.assertEqual(by_new["STK-001"]["db_status"], "in_stock")
        self.assertEqual(by_new["FAN-001"]["actors"], ["演員B", "演員C"])
        self.assertFalse(by_new["FAN-001"]["magnets_loaded"])

        hot_res = svc.pilot_search(mode="tophot", query="", limit=10, source_factory=_FakePilotSource)
        hot_codes = [it["canonical_code"] for it in hot_res["items"]]
        self.assertEqual(hot_codes, ["HOT-W1", "NEW-D1", "FAN-001"])

    def test_fill_video_cover_from_url_and_guards(self) -> None:
        svc = self.server.service
        seen_urls: list[str] = []

        def _fake_cover_dl(_client, url: str, dst: Path) -> tuple[bool, int, str]:
            seen_urls.append(url)
            dst.parent.mkdir(parents=True, exist_ok=True)
            data = b"\xff\xd8\xff\xe0" + b"F" * 8000
            dst.write_bytes(data)
            return True, len(data), "jpeg ok"

        # 案例 A：缺封面且 is_metadata_locked=1 之作品，自動升級 /covers/、存入 EVA_COVERS，且不改動主表 metadata
        res_a = svc.fill_video_cover_from_url(
            self.vid_locked,
            cover_url="https://c0.jdbstatic.com/thumbs/lo/LOCK001.jpg",
            cover_downloader=_fake_cover_dl,
        )
        self.assertTrue(res_a["ok"])
        self.assertTrue(res_a["downloaded"])
        self.assertFalse(res_a["skipped"])
        self.assertEqual(seen_urls, ["https://c0.jdbstatic.com/covers/lo/LOCK001.jpg"])
        self.assertEqual(res_a["relative_path"], "L/LOCK/LOCK-001/LOCK-001-cover.jpg")
        self.assertTrue((self.cover_dir / "L/LOCK/LOCK-001/LOCK-001-cover.jpg").is_file())

        conn = connect_db(self.db_path, read_only=True)
        try:
            vrow = conn.execute("SELECT title FROM videos WHERE video_id=?", (self.vid_locked,)).fetchone()
            self.assertEqual(vrow["title"], "人工保護原標題")
            mrow = conn.execute(
                "SELECT asset_type, is_primary, status, relative_path FROM media_files WHERE video_id=? AND asset_type='cover'",
                (self.vid_locked,),
            ).fetchone()
            self.assertIsNotNone(mrow)
            self.assertEqual(mrow["is_primary"], 1)
            self.assertEqual(mrow["status"], "present")
            self.assertEqual(mrow["relative_path"], "L/LOCK/LOCK-001/LOCK-001-cover.jpg")
            lrow = conn.execute(
                "SELECT location_state, relative_path FROM physical_locations WHERE video_id=? AND asset_type='cover'",
                (self.vid_locked,),
            ).fetchone()
            self.assertIsNotNone(lrow)
            self.assertEqual(lrow["location_state"], "active")
        finally:
            conn.close()

        # 案例 B：已有本機封面時略過不重複下載／不覆蓋
        res_b = svc.fill_video_cover_from_url(
            self.vid_locked,
            cover_url="https://c0.jdbstatic.com/thumbs/lo/LOCK001_NEW.jpg",
            cover_downloader=_fake_cover_dl,
        )
        self.assertTrue(res_b["ok"])
        self.assertFalse(res_b["downloaded"])
        self.assertTrue(res_b["skipped"])
        self.assertEqual(len(seen_urls), 1)

        # 案例 C：HTTP 內網 SSRF 攔截 400、未知 video_id 回傳 404
        self.assertEqual(
            self._req("POST", f"/api/videos/{self.vid_stock}/cover-from-url", {"cover_url": "http://127.0.0.1/x.jpg"})[0],
            400,
        )
        self.assertEqual(
            self._req("POST", "/api/videos/999999/cover-from-url", {"cover_url": "https://example.com/x.jpg"})[0],
            404,
        )

        # 案例 D：唯讀模式強制回傳 403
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
            self.assertEqual(
                self._req(
                    "POST",
                    f"/api/videos/{self.vid_stock}/cover-from-url",
                    {"cover_url": "https://example.com/a.jpg"},
                    base=ro_base,
                )[0],
                403,
            )
        finally:
            ro_srv.shutdown()
            ro_srv.server_close()


if __name__ == "__main__":
    unittest.main()
