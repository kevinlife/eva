"""「小姐姐狂想曲」Web REST API 與 EvaService 自動化驗收測試。"""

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


def _create_test_schema(conn: sqlite3.Connection) -> None:
    """從真實 mv.db 複製完整表格／視圖／索引結構建立隔離測試庫。"""
    src = connect_db("/vol1/1000/Share/AGY/Eva/data/mv.db", read_only=True)
    try:
        rows = src.execute(
            """
            SELECT type, name, sql FROM sqlite_master
            WHERE sql IS NOT NULL
              AND name NOT LIKE 'sqlite_%'
              AND name NOT LIKE '%_fts_%'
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


def _make_settings(tmp_dir: Path, db_path: Path) -> EvaSettings:
    avs_root = tmp_dir / "avs"
    cover_dir = tmp_dir / "covers"
    thumb_dir = cover_dir / ".thumbs"
    backup_dir = tmp_dir / "backups"
    avs_root.mkdir(parents=True, exist_ok=True)
    cover_dir.mkdir(parents=True, exist_ok=True)
    backup_dir.mkdir(parents=True, exist_ok=True)
    return EvaSettings(
        env_file=None,
        db_path=db_path,
        backup_dir=backup_dir,
        avs_root=avs_root,
        avs_smb_unc=r"\\spa\JCD\AVS",
        avs_macos_smb="smb://spa/JCD/AVS",
        cover_dir=cover_dir,
        thumb_cache_dir=thumb_dir,
        dedup_quarantine_dir=tmp_dir / "quarantine",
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
    )


class TestWebAPI(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "test_mv.db"
        self.settings = _make_settings(self.tmp_dir, self.db_path)

        conn = connect_db(self.db_path)
        _create_test_schema(conn)
        conn.execute(
            """
            INSERT INTO storage_roots (root_code, display_name, nas_linux_path, smb_unc_path, macos_smb_path, pool_group, is_active, is_legacy)
            VALUES
                ('JCD_AVS', 'JCD 主庫', ?, '\\\\spa\\JCD\\AVS', 'smb://spa/JCD/AVS', 'p1', 1, 0),
                ('EVA_COVERS', '本機封面庫', ?, NULL, NULL, 'cov', 1, 0),
                ('PSE_CACHEDEV3', 'PSE 歷史槽', '/share/CACHEDEV3_DATA/PSE', '\\\\spa\\PSE', 'smb://spa/PSE', 'p0', 0, 1)
            """,
            (str(self.settings.avs_root), str(self.settings.cover_dir)),
        )
        conn.commit()

        # 建立測試封面圖檔
        cov_file = self.settings.cover_dir / "S" / "SNOS" / "SNOS-535" / "SNOS-535.jpg"
        cov_file.parent.mkdir(parents=True, exist_ok=True)
        cov_file.write_bytes(b"\xff\xd8\xff\xe0TESTJPEGDATA")

        with EvaWriter(conn=conn, auto_fts=False) as writer:
            roots = {
                str(r["root_code"]): int(r["root_id"])
                for r in conn.execute("SELECT root_code, root_id FROM storage_roots")
            }
            self.vid1 = writer.upsert_crawled_video(
                raw_code="SNOS-535",
                source="javdb",
                title="測試典藏作品 靜謐午後",
                release_date="2026-12-22",
                actors=["河北彩花"],
                maker="S1 NO.1 STYLE",
                rating=4.65,
                votes=1200,
                magnets=[
                    {
                        "info_hash": "a" * 40,
                        "magnet_uri": "magnet:?xt=urn:btih:" + "a" * 40 + "&dn=SNOS-535_C_LTX",
                        "size_text": "10.5 GB",
                        "size_bytes": 11274289152,
                        "is_4k": 0,
                        "is_ltx": 1,
                        "has_ch_sub": 1,
                        "is_uncensored": 1,
                    },
                    {
                        "info_hash": "b" * 40,
                        "magnet_uri": "magnet:?xt=urn:btih:" + "b" * 40 + "&dn=SNOS-535",
                        "size_text": "6.2 GB",
                        "size_bytes": 6657199308,
                        "is_4k": 0,
                        "is_ltx": 0,
                        "has_ch_sub": 0,
                        "is_uncensored": 0,
                    },
                ],
            )
            writer.upsert_media_file_and_location(
                video_id=self.vid1,
                storage_root_id=roots["JCD_AVS"],
                relative_path="S/SNOS/SNOS-535/SNOS-535_C.mp4",
                size_bytes=5_000_000_000,
                is_primary=1,
            )
            self.cov_file_id, _ = writer.upsert_media_file_and_location(
                video_id=self.vid1,
                storage_root_id=roots["EVA_COVERS"],
                relative_path="S/SNOS/SNOS-535/SNOS-535.jpg",
                size_bytes=cov_file.stat().st_size,
                asset_type="cover",
                is_primary=1,
            )
            writer.ensure_physical_location(
                video_id=self.vid1,
                file_id=None,
                location_type="folder",
                asset_type=None,
                storage_root_id=roots["PSE_CACHEDEV3"],
                relative_path="Arzon/_D/SNOS-535",
                location_state="moved_out",
                evidence_source="merge_av3",
            )

            # 建立一筆待識別作品供轉正測試
            self.vid_unid = writer.create_uncoded_video(
                code_status="unidentified",
                title="待識別影片",
            )
            writer.upsert_media_file_and_location(
                video_id=self.vid_unid,
                storage_root_id=roots["JCD_AVS"],
                relative_path="!/unknown_clip.mp4",
                size_bytes=1_234_567,
            )

        rebuild_all_fts(conn)
        conn.commit()
        conn.close()

        # 準備靜態目錄與伺服器
        static_dir = self.tmp_dir / "dist"
        static_dir.mkdir(exist_ok=True)
        (static_dir / "index.html").write_text("<html><body>小姐姐狂想曲</body></html>", encoding="utf-8")

        self.logger = EvaLogger(program="test-web", min_level="error")
        self.server = create_server(
            host="127.0.0.1",
            port=0,
            settings=self.settings,
            static_dir=static_dir,
            logger=self.logger,
        )
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.logger.close()
        self._tmp.cleanup()

    def _req_json(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = Request(self.base_url + path, data=data, headers=headers, method=method)
        try:
            with urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except HTTPError as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    def test_health_overview_and_search(self) -> None:
        st, health = self._req_json("GET", "/api/health")
        self.assertEqual(st, 200)
        self.assertEqual(health["status"], "ok")

        st, ov = self._req_json("GET", "/api/stats/overview")
        self.assertEqual(st, 200)
        self.assertEqual(ov["counts"]["total_videos"], 2)
        self.assertEqual(ov["counts"]["ltx_magnets"], 1)

        st, res = self._req_json("GET", "/api/search?q=snos535&is_ltx=1&is_ch_sub=1")
        self.assertEqual(st, 200)
        self.assertEqual(res["total"], 1)
        self.assertEqual(res["items"][0]["canonical_code"], "SNOS-535")
        self.assertTrue(res["items"][0]["mag_has_ltx"])
        self.assertTrue(res["items"][0].get("primary_cover_ver"))

        # FC2 篩選膠囊（code_prefix 與 is_fc2 相容參數）
        st, fc2_none = self._req_json("GET", "/api/search?code_prefix=FC2")
        self.assertEqual(st, 200)
        self.assertEqual(fc2_none["total"], 0)
        st, fc2_alias = self._req_json("GET", "/api/search?is_fc2=1")
        self.assertEqual(st, 200)
        self.assertEqual(fc2_alias["total"], 0)
        st, snos_pfx = self._req_json("GET", "/api/search?code_prefix=SNOS")
        self.assertEqual(st, 200)
        self.assertEqual(snos_pfx["total"], 1)

    def test_detail_patch_and_cover_etag(self) -> None:
        st, det = self._req_json("GET", f"/api/videos/{self.vid1}")
        self.assertEqual(st, 200)
        self.assertEqual(len(det["magnets"]), 2)
        self.assertEqual(det["magnets"][0]["is_best_choice"], 1)
        self.assertEqual(det["magnets"][0]["is_ltx"], 1)

        st, patched = self._req_json(
            "PATCH",
            f"/api/videos/{self.vid1}",
            {"title": "已人工鎖定標題", "is_metadata_locked": True, "actors": ["河北彩花", "三上悠亞"]},
        )
        self.assertEqual(st, 200)
        self.assertTrue(patched["video"]["is_metadata_locked"])
        self.assertEqual(patched["video"]["title"], "已人工鎖定標題")
        self.assertEqual(len(patched["actors"]), 2)

        # 封面版本指紋與縮圖 Cache-Control / ETag 304 快取驗證
        cover_items = [f for f in patched["media_files"] if f["asset_type"] in ("cover", "fanart")]
        self.assertTrue(cover_items)
        cover_ver_before = cover_items[0].get("cover_ver")
        self.assertTrue(cover_ver_before)

        # 無 ?v= 時必須 revalidate，避免舊封面卡在瀏覽器快取
        with urlopen(f"{self.base_url}/api/media/{self.cov_file_id}/thumb?w=480", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.headers.get("Cache-Control"), "public, max-age=0, must-revalidate")
            etag = resp.headers.get("ETag")
            self.assertTrue(etag)
            self.assertTrue(resp.read().startswith(b"\xff\xd8\xff"))

        req304 = Request(
            f"{self.base_url}/api/media/{self.cov_file_id}/thumb?w=480",
            headers={"If-None-Match": str(etag)},
        )
        with self.assertRaises(HTTPError) as ctx:
            urlopen(req304, timeout=5)
        self.assertEqual(ctx.exception.code, 304)
        self.assertEqual(ctx.exception.headers.get("Cache-Control"), "public, max-age=0, must-revalidate")

        # 帶 ?v= 時回傳 immutable 長期快取
        with urlopen(
            f"{self.base_url}/api/media/{self.cov_file_id}/thumb?w=480&v={cover_ver_before}",
            timeout=5,
        ) as resp_v:
            self.assertEqual(resp_v.status, 200)
            self.assertEqual(resp_v.headers.get("Cache-Control"), "public, max-age=604800, immutable")
            self.assertTrue(resp_v.read().startswith(b"\xff\xd8\xff"))

        # 更新磁碟原圖後，primary_cover_ver 與 cover_ver 應立即改變
        cov_path = self.settings.cover_dir / "S" / "SNOS" / "SNOS-535" / "SNOS-535.jpg"
        cov_path.write_bytes(b"\xff\xd8\xff\xe0UPDATED_COVER_BYTES_123456")
        st, res_after = self._req_json("GET", "/api/search?q=snos535")
        self.assertEqual(st, 200)
        cover_ver_after = res_after["items"][0].get("primary_cover_ver")
        self.assertTrue(cover_ver_after)
        self.assertNotEqual(cover_ver_after, cover_ver_before)
        st, det_after = self._req_json("GET", f"/api/videos/{self.vid1}")
        self.assertEqual(st, 200)
        cover_after = [f for f in det_after["media_files"] if f["asset_type"] in ("cover", "fanart")][0]
        self.assertEqual(cover_after.get("cover_ver"), cover_ver_after)

    def test_ops_backup_and_removed_endpoints_404(self) -> None:
        # 驗證已移除的舊路徑反查 / 待識別轉正 / NAS 掃描 Web API 端點均回傳 404
        for method, path, body in [
            ("GET", "/api/locations/lookup?q=Arzon/_D/SNOS-535", None),
            ("GET", "/api/triage?status=unidentified", None),
            ("GET", f"/api/triage/{self.vid_unid}/promote-preview?code=snos-535", None),
            ("POST", f"/api/triage/{self.vid_unid}/promote", {"code": "SNOS-535"}),
            ("POST", "/api/triage/collect-uncoded", {"dry_run": True}),
            ("GET", "/api/scanner/status", None),
            ("POST", "/api/scanner/run", {"dry_run": True}),
        ]:
            st, _ = self._req_json(method, path, body)
            self.assertEqual(st, 404, f"預期 {method} {path} 回傳 404，實際 {st}")

        # 備份前 overview.last_backup 應為 None
        st, ov_before = self._req_json("GET", "/api/stats/overview")
        self.assertEqual(st, 200)
        self.assertIsNone(ov_before["last_backup"])

        # SQLite WAL 線上備份
        st, bk = self._req_json("POST", "/api/ops/backup", {})
        self.assertEqual(st, 200)
        self.assertTrue(Path(bk["backup_path"]).is_file())
        self.assertGreater(bk["size_bytes"], 0)

        # 備份後 overview.last_backup 應回傳最新檔名、大小與時間（不暴露主機絕對路徑）
        st, ov_after = self._req_json("GET", "/api/stats/overview")
        self.assertEqual(st, 200)
        self.assertIsNotNone(ov_after["last_backup"])
        self.assertEqual(ov_after["last_backup"]["filename"], bk["filename"])
        self.assertEqual(ov_after["last_backup"]["size_bytes"], bk["size_bytes"])
        self.assertIn("created_at", ov_after["last_backup"])
        self.assertNotIn("backup_path", ov_after["last_backup"])

    def test_mirrored_thumb_path_and_cli_dry_run(self) -> None:
        from eva.services.thumbs import build_thumb_cache_path, run_build_thumbs

        p = build_thumb_cache_path(
            self.settings.thumb_cache_dir,
            "S/SNOS/SNOS-535/1490442L_C.jpg",
            560,
        )
        self.assertEqual(
            p,
            (self.settings.thumb_cache_dir / "S/SNOS/SNOS-535/1490442L_C_w560.webp").resolve(),
        )
        with self.assertRaises(ValueError):
            build_thumb_cache_path(self.settings.thumb_cache_dir, "../../etc/passwd", 320)

        rep = run_build_thumbs(
            self.settings,
            self.logger,
            dry_run=True,
            widths=(320, 560),
        )
        self.assertEqual(rep.covers_scanned, 1)
        self.assertEqual(rep.generated, 2)
        self.assertEqual(rep.errors, 0)

        # 驗證 --limit 只計算「縮圖不完整」的原圖（已完整的會被自動跳過）
        cov2 = self.settings.cover_dir / "A" / "ABP" / "ABP-001" / "ABP-001.jpg"
        cov2.parent.mkdir(parents=True, exist_ok=True)
        cov2.write_bytes(b"\xff\xd8\xff\xe0TEST2")
        conn = connect_db(self.db_path)
        with EvaWriter(conn=conn, auto_fts=False) as w:
            roots = {str(r["root_code"]): int(r["root_id"]) for r in conn.execute("SELECT root_code, root_id FROM storage_roots")}
            v2, _ = w.find_or_create_coded_video("ABP-001")
            w.upsert_media_file_and_location(
                video_id=v2,
                storage_root_id=roots["EVA_COVERS"],
                relative_path="A/ABP/ABP-001/ABP-001.jpg",
                size_bytes=cov2.stat().st_size,
                asset_type="cover",
            )
        conn.close()
        # 假裝第一張 (SNOS-535) 兩種寬度都已經是最新的快取
        for width in (320, 560):
            cf = build_thumb_cache_path(self.settings.thumb_cache_dir, "S/SNOS/SNOS-535/SNOS-535.jpg", width)
            cf.parent.mkdir(parents=True, exist_ok=True)
            cf.write_bytes(b"WEBP")
        rep_lim = run_build_thumbs(
            self.settings,
            self.logger,
            dry_run=True,
            widths=(320, 560),
            limit=1,
        )
        self.assertEqual(rep_lim.covers_scanned, 2)
        self.assertEqual(rep_lim.skipped_fresh, 2)
        self.assertEqual(rep_lim.generated, 2)

    def test_readonly_mode_and_export_viewer(self) -> None:
        from eva.services.viewer_exporter import run_export_viewer

        ro_server = create_server(
            host="127.0.0.1",
            port=0,
            settings=self.settings,
            static_dir=self.tmp_dir / "dist",
            logger=self.logger,
            readonly=True,
        )
        ro_url = f"http://127.0.0.1:{ro_server.server_port}"
        ro_thread = threading.Thread(target=ro_server.serve_forever, daemon=True)
        ro_thread.start()
        try:
            with urlopen(f"{ro_url}/api/health", timeout=5) as resp:
                h = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(h["readonly"])

            # 唯讀模式下寫入 / 備份 / 熱門查詢 / 搬移任務 / 線上查詢一律 403
            for method, path, body in [
                ("GET", "/api/ops/hot-facets", None),
                ("GET", "/api/jobs", None),
                ("PATCH", f"/api/videos/{self.vid1}", {"title": "forbidden"}),
                ("POST", "/api/ops/backup", {}),
                ("POST", "/api/pilot/search", {"mode": "code", "query": "SNOS-535"}),
            ]:
                data = json.dumps(body).encode("utf-8") if body is not None else None
                headers = {"Content-Type": "application/json"} if data is not None else {}
                req = Request(ro_url + path, data=data, headers=headers, method=method)
                with self.assertRaises(HTTPError) as ctx:
                    urlopen(req, timeout=5)
                self.assertEqual(ctx.exception.code, 403)

            # 唯讀模式下 overview.last_backup 強制為 None
            with urlopen(f"{ro_url}/api/stats/overview", timeout=5) as resp:
                ro_ov = json.loads(resp.read().decode("utf-8"))
                self.assertIsNone(ro_ov["last_backup"])

            # 查詢功能仍正常運作
            with urlopen(f"{ro_url}/api/search?q=SNOS-535", timeout=5) as resp:
                s = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(s["total"], 1)
        finally:
            ro_server.shutdown()
            ro_server.server_close()

        # 驗證匯出的精簡查詢包不含爬蟲/管理模組且可獨立載入
        out_dir = self.tmp_dir / "exported_viewer"
        exp_rep = run_export_viewer(
            self.settings,
            self.logger,
            output_dir=out_dir,
            with_db=True,
            compact_db=True,
        )
        self.assertTrue((out_dir / "viewer_server.py").is_file())
        self.assertTrue((out_dir / "data" / "mv.db").is_file())
        self.assertFalse((out_dir / "eva" / "sources").exists())
        self.assertFalse((out_dir / "eva" / "services" / "scanner.py").exists())
        self.assertFalse((out_dir / "eva" / "core" / "eva_writer.py").exists())
        self.assertLess(exp_rep.code_bytes, 300 * 1024)

    def test_download_submit_guards_and_success(self) -> None:
        from unittest.mock import patch

        st, health = self._req_json("GET", "/api/health")
        self.assertEqual(st, 200)
        self.assertIn("downloaders", health)
        self.assertIn("aria2", health["downloaders"])
        self.assertIn("lite115", health["downloaders"])

        # 新增一部無 NAS 在庫的作品
        conn = connect_db(self.db_path)
        with EvaWriter(conn=conn, auto_fts=False) as w:
            vid_nostock, _ = w.find_or_create_coded_video("NOSTOCK-001", title="無庫存測試片")
        conn.close()

        mag = "magnet:?xt=urn:btih:fedcba9876543210fedcba9876543210fedcba98"

        # 已有 NAS 在庫（self.vid1）必須擋下 (400)
        st_stock, err_stock = self._req_json(
            "POST",
            "/api/downloads/submit",
            {"tool": "aria2", "magnet_uri": mag, "video_id": self.vid1, "code": "SNOS-535"},
        )
        self.assertEqual(st_stock, 400)
        self.assertIn("在庫", err_stock["error"])

        # 無效磁力 (400)
        st_bad, _ = self._req_json(
            "POST",
            "/api/downloads/submit",
            {"tool": "aria2", "magnet_uri": "http://example.com/a", "video_id": vid_nostock},
        )
        self.assertEqual(st_bad, 400)

        # 無庫存 + 非唯讀：成功呼叫下載器
        fake_res = {"ok": True, "tool": "aria2", "gid": "gid-ok", "message": "已送出"}
        with patch("eva.services.downloader.submit_single_magnet", return_value=fake_res) as mock_sub:
            st_ok, body_ok = self._req_json(
                "POST",
                "/api/downloads/submit",
                {"tool": "aria2", "magnet_uri": mag, "video_id": vid_nostock, "code": "NOSTOCK-001"},
            )
            self.assertEqual(st_ok, 200)
            self.assertTrue(body_ok["ok"])
            mock_sub.assert_called_once()

        # 唯讀模式必須回 403
        ro_server = create_server(
            host="127.0.0.1",
            port=0,
            settings=self.settings,
            static_dir=self.tmp_dir / "dist",
            logger=self.logger,
            readonly=True,
        )
        ro_url = f"http://127.0.0.1:{ro_server.server_port}"
        ro_thread = threading.Thread(target=ro_server.serve_forever, daemon=True)
        ro_thread.start()
        try:
            req = Request(
                ro_url + "/api/downloads/submit",
                data=json.dumps({"tool": "115lite", "magnet_uri": mag, "video_id": vid_nostock}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(HTTPError) as ctx:
                urlopen(req, timeout=5)
            self.assertEqual(ctx.exception.code, 403)
        finally:
            ro_server.shutdown()
            ro_server.server_close()

    def test_review_stock_filter(self) -> None:
        from datetime import datetime, timedelta, timezone

        now = datetime.now(timezone(timedelta(hours=8)))
        recent_ts = (now - timedelta(days=5)).strftime("%Y-%m-%d %H:%M:%S")
        old_ts = (now - timedelta(days=45)).strftime("%Y-%m-%d %H:%M:%S")

        conn = connect_db(self.db_path)
        with EvaWriter(conn=conn, auto_fts=False) as w:
            # 符合審查條件：近 30 日 + 無 NAS 在庫 + 有磁力 + 有封面（來源 cover_url）
            v_ok, _ = w.find_or_create_coded_video("REV-001", title="符合審查")
            conn.execute("UPDATE videos SET created_at=? WHERE video_id=?", (recent_ts, v_ok))
            w.upsert_video_source(v_ok, "javdb", cover_url="https://example.com/rev001.jpg")
            w.upsert_magnets(
                v_ok,
                "javdb",
                [{
                    "info_hash": "1111111111111111111111111111111111111111",
                    "magnet_uri": "magnet:?xt=urn:btih:1111111111111111111111111111111111111111",
                    "size_bytes": 1000,
                }],
            )

            # 超過 30 日（應排除）
            v_old, _ = w.find_or_create_coded_video("REV-OLD", title="逾期")
            conn.execute("UPDATE videos SET created_at=? WHERE video_id=?", (old_ts, v_old))
            w.upsert_video_source(v_old, "javdb", cover_url="https://example.com/revold.jpg")
            w.upsert_magnets(
                v_old,
                "javdb",
                [{
                    "info_hash": "2222222222222222222222222222222222222222",
                    "magnet_uri": "magnet:?xt=urn:btih:2222222222222222222222222222222222222222",
                    "size_bytes": 1000,
                }],
            )

            # 無磁力（應排除）
            v_nomag, _ = w.find_or_create_coded_video("REV-NOMAG", title="無磁力")
            conn.execute("UPDATE videos SET created_at=? WHERE video_id=?", (recent_ts, v_nomag))
            w.upsert_video_source(v_nomag, "javdb", cover_url="https://example.com/revnomag.jpg")

            # 無封面（應排除）
            v_nocov, _ = w.find_or_create_coded_video("REV-NOCOV", title="無封面")
            conn.execute("UPDATE videos SET created_at=? WHERE video_id=?", (recent_ts, v_nocov))
            w.upsert_magnets(
                v_nocov,
                "javdb",
                [{
                    "info_hash": "3333333333333333333333333333333333333333",
                    "magnet_uri": "magnet:?xt=urn:btih:3333333333333333333333333333333333333333",
                    "size_bytes": 1000,
                }],
            )

            # 已有 NAS 在庫（self.vid1，即使更新為最近 30 日仍應排除）
            conn.execute("UPDATE videos SET created_at=? WHERE video_id=?", (recent_ts, self.vid1))
        conn.close()

        st, res = self._req_json("GET", "/api/search?stock=review")
        self.assertEqual(st, 200)
        codes = [it["canonical_code"] for it in res["items"]]
        self.assertEqual(codes, ["REV-001"])

    def test_storage_root_container_mount_mapping(self) -> None:
        from eva.api.service import EvaService

        cont_root = self.tmp_dir / "container_avs"
        cont_avs = cont_root / "1000-0-85ffee02" / "AVS"
        cont_fc2 = cont_root / "1000-0-85ffee02" / "FC2"
        cont_csd = cont_root / "1000-0-966c015b"
        cont_covers = self.tmp_dir / "container_covers"
        cont_avs.mkdir(parents=True, exist_ok=True)
        cont_fc2.mkdir(parents=True, exist_ok=True)
        cont_csd.mkdir(parents=True, exist_ok=True)  # 空佔位目錄（模擬未掛載）
        cont_covers.mkdir(parents=True, exist_ok=True)
        (cont_avs / "sample.mp4").write_bytes(b"v")
        (cont_fc2 / "fc2.mp4").write_bytes(b"v")
        (cont_covers / "cover.jpg").write_bytes(b"c")

        db_map_path = self.tmp_dir / "mount_map_mv.db"
        conn = connect_db(db_map_path)
        _create_test_schema(conn)
        conn.execute(
            """
            INSERT INTO storage_roots (root_code, display_name, nas_linux_path, smb_unc_path, macos_smb_path, pool_group, is_active, is_legacy)
            VALUES
                ('JCD_AVS', 'JCD 主庫', '/vol02/1000-0-85ffee02/AVS', NULL, NULL, 'p1', 1, 0),
                ('JCD_FC2', 'JCD FC2', '/vol02/1000-0-85ffee02/FC2', NULL, NULL, 'p1', 1, 0),
                ('CSD_VOL02', 'CSD 儲存池', '/vol02/1000-0-966c015b', NULL, NULL, 'p2', 1, 0),
                ('EVA_COVERS', '本機封面庫', '/vol1/1000/Share/AVS', NULL, NULL, 'cov', 1, 0),
                ('PSE_CACHEDEV3', 'PSE 歷史槽', '/share/CACHEDEV3_DATA/PSE', NULL, NULL, 'p0', 0, 1)
            """
        )
        with EvaWriter(conn=conn, auto_fts=False) as w:
            csd_root_id = int(
                conn.execute("SELECT root_id FROM storage_roots WHERE root_code='CSD_VOL02'").fetchone()[0]
            )
            vid, _ = w.find_or_create_coded_video("CSD-001", title="CSD 測試")
            w.upsert_media_file_and_location(
                video_id=vid,
                storage_root_id=csd_root_id,
                relative_path="CSD-001.mp4",
                size_bytes=100,
                is_primary=1,
            )
        conn.commit()
        conn.close()

        settings = _make_settings(self.tmp_dir, db_map_path)
        settings.avs_root = cont_avs
        settings.cover_dir = cont_covers
        ov = EvaService(settings).get_overview_stats()
        mounted_by_code = {r["root_code"]: bool(r["mounted"]) for r in ov["storage_roots"]}

        self.assertTrue(mounted_by_code["JCD_AVS"])
        self.assertTrue(mounted_by_code["JCD_FC2"])
        self.assertTrue(mounted_by_code["EVA_COVERS"])
        self.assertFalse(mounted_by_code["CSD_VOL02"])
        self.assertFalse(mounted_by_code["PSE_CACHEDEV3"])

    def test_all_sort_directions_with_nulls_last(self) -> None:
        conn = connect_db(self.db_path)
        with EvaWriter(conn=conn, auto_fts=False) as w:
            v_low, _ = w.find_or_create_coded_video("AAA-001", title="低分小檔舊片")
            conn.execute(
                "UPDATE videos SET release_date='2024-01-01', updated_at='2026-01-01 00:00:00' WHERE video_id=?",
                (v_low,),
            )
            w.upsert_video_source(v_low, "javdb", rating=2.5)
            w.upsert_magnets(
                v_low,
                "javdb",
                [{
                    "info_hash": "d" * 40,
                    "magnet_uri": "magnet:?xt=urn:btih:" + "d" * 40,
                    "size_bytes": 500_000_000,
                }],
            )
            # v_null：無評分、無容量、無發行日（self.vid_unid 亦無番號）
            conn.execute(
                "UPDATE videos SET release_date=NULL, updated_at='2026-06-01 00:00:00' WHERE video_id=?",
                (self.vid_unid,),
            )
            conn.execute(
                "UPDATE videos SET updated_at='2027-01-02 00:00:00' WHERE video_id=?",
                (self.vid1,),
            )
        conn.commit()
        conn.close()

        def codes_for(sort_key: str) -> list[str | None]:
            st, res = self._req_json("GET", f"/api/search?sort={sort_key}&page_size=20")
            self.assertEqual(st, 200)
            return [it["canonical_code"] for it in res["items"]]

        # 無番號永遠置底
        self.assertEqual(codes_for("code_asc"), ["AAA-001", "SNOS-535", None])
        self.assertEqual(codes_for("code_desc"), ["SNOS-535", "AAA-001", None])
        # 無評分永遠置底
        self.assertEqual(codes_for("rating_desc"), ["SNOS-535", "AAA-001", None])
        self.assertEqual(codes_for("rating_asc"), ["AAA-001", "SNOS-535", None])
        # 無發行日永遠置底
        self.assertEqual(codes_for("release_desc"), ["SNOS-535", "AAA-001", None])
        self.assertEqual(codes_for("release_asc"), ["AAA-001", "SNOS-535", None])
        # 容量升／降冪：小檔 < 大檔，0B（AAA-001 是 500MB、SNOS-535 是 5GB、vid_unid 是 1.2MB）
        self.assertEqual(codes_for("size_desc"), ["SNOS-535", "AAA-001", None])
        self.assertEqual(codes_for("size_asc"), [None, "AAA-001", "SNOS-535"])
        # 更新時間升／降冪
        self.assertEqual(codes_for("updated_desc"), ["SNOS-535", None, "AAA-001"])
        self.assertEqual(codes_for("updated_asc"), ["AAA-001", None, "SNOS-535"])

    def test_hot_facets_and_maker_series_prefix_search(self) -> None:
        conn = connect_db(self.db_path)
        with EvaWriter(conn=conn, auto_fts=True) as w:
            v_sw, _ = w.find_or_create_coded_video(
                "SW-001",
                title="SW 測試片",
                maker="測試片商A",
                series="測試系列X",
            )
            v_swag, _ = w.find_or_create_coded_video(
                "SWAG-001",
                title="SWAG 測試片",
                maker="測試片商A",
                series="測試系列Y",
            )
            w.upsert_actors(v_sw, ["演員甲"])
        conn.commit()
        conn.close()

        # 四大熱門維度排行與關鍵字過濾
        st, facets = self._req_json("GET", "/api/ops/hot-facets?limit=60")
        self.assertEqual(st, 200)
        self.assertEqual(facets["limit"], 60)
        self.assertIn("actors", facets)
        self.assertIn("makers", facets)
        self.assertIn("series", facets)
        self.assertIn("prefixes", facets)
        maker_map = {m["label"]: m["video_count"] for m in facets["makers"]}
        self.assertEqual(maker_map["測試片商A"], 2)
        series_map = {s["label"]: s["video_count"] for s in facets["series"]}
        self.assertEqual(series_map["測試系列X"], 1)
        prefix_map = {p["label"]: p["video_count"] for p in facets["prefixes"]}
        self.assertEqual(prefix_map["SW"], 1)
        self.assertEqual(prefix_map["SWAG"], 1)

        st, filtered = self._req_json("GET", "/api/ops/hot-facets?q=SWAG&limit=30")
        self.assertEqual(st, 200)
        self.assertEqual([p["label"] for p in filtered["prefixes"]], ["SWAG"])

        # maker / series / code_prefix 精準搜尋（SW 不會誤中 SWAG-001）
        from urllib.parse import quote
        st, by_maker = self._req_json("GET", f"/api/search?maker={quote('測試片商A')}")
        self.assertEqual(st, 200)
        self.assertEqual(by_maker["total"], 2)

        st, by_series = self._req_json("GET", f"/api/search?series={quote('測試系列X')}")
        self.assertEqual(st, 200)
        self.assertEqual([it["canonical_code"] for it in by_series["items"]], ["SW-001"])

        st, by_pfx = self._req_json("GET", "/api/search?code_prefix=SW")
        self.assertEqual(st, 200)
        self.assertEqual([it["canonical_code"] for it in by_pfx["items"]], ["SW-001"])

    def test_overview_storage_roots_sorted_and_aria2_inbox(self) -> None:
        inbox = self.tmp_dir / "aria2_inbox"
        sub = inbox / "SAMPLE-001"
        sub.mkdir(parents=True, exist_ok=True)
        (sub / "SAMPLE-001.mp4").write_bytes(b"video")
        (sub / "readme.txt").write_bytes(b"junk")
        (sub / ".hidden.mp4").write_bytes(b"skip")

        self.settings.inbox_dir = inbox
        self.settings.inbox_display_path = "/vol1/1000/Aria2"

        st, ov = self._req_json("GET", "/api/stats/overview")
        self.assertEqual(st, 200)
        roots = ov["storage_roots"]
        codes = [r["root_code"] for r in roots]
        self.assertEqual(codes, sorted(codes, key=lambda c: c.upper()))

        aria2_root = next(r for r in roots if r["root_code"] == "ARIA2_INBOX")
        self.assertEqual(aria2_root["display_name"], "Aria2下載池")
        self.assertEqual(aria2_root["nas_linux_path"], "/vol1/1000/Aria2")
        self.assertTrue(aria2_root["mounted"])
        self.assertEqual(aria2_root["present_files"], 2)
        self.assertEqual(aria2_root["present_videos"], 1)

        # 不存在的目錄在重新執行「掛載狀態檢測」後應回報未掛載且檔案數為 0
        self.settings.inbox_dir = self.tmp_dir / "not_mounted_inbox"
        st, ov_off = self._req_json("POST", "/api/ops/mounts/refresh", {})
        self.assertEqual(st, 200)
        aria2_off = next(r for r in ov_off["storage_roots"] if r["root_code"] == "ARIA2_INBOX")
        self.assertFalse(aria2_off["mounted"])
        self.assertEqual(aria2_off["present_files"], 0)
        self.assertEqual(aria2_off["present_videos"], 0)

        # 唯讀模式不暴露 Aria2下載池 監控項目
        ro_server = create_server(
            host="127.0.0.1",
            port=0,
            settings=self.settings,
            static_dir=self.tmp_dir / "dist",
            logger=self.logger,
            readonly=True,
        )
        ro_url = f"http://127.0.0.1:{ro_server.server_port}"
        ro_thread = threading.Thread(target=ro_server.serve_forever, daemon=True)
        ro_thread.start()
        try:
            with urlopen(f"{ro_url}/api/stats/overview", timeout=5) as resp:
                ro_ov = json.loads(resp.read().decode("utf-8"))
            self.assertNotIn("ARIA2_INBOX", [r["root_code"] for r in ro_ov["storage_roots"]])
        finally:
            ro_server.shutdown()
            ro_server.server_close()

    def test_series_translations_bilingual_and_zh_search(self) -> None:
        from urllib.parse import quote
        from eva.core.db import ensure_series_translations_table

        conn = connect_db(self.db_path)
        try:
            ensure_series_translations_table(conn)
            target_vid = int(conn.execute("SELECT video_id FROM videos ORDER BY video_id LIMIT 1").fetchone()[0])
            conn.execute("UPDATE videos SET series = '脅迫スイートルーム' WHERE video_id = ?", (target_vid,))
            conn.execute(
                """
                INSERT INTO series_translations (series_name, name_zh, updated_at)
                VALUES ('脅迫スイートルーム', '脅迫套房', '2027-01-02 22:00:00')
                """
            )
            conn.commit()
        finally:
            conn.close()

        # 1. 熱門查詢支援中文關鍵字反查日文系列並回傳 label_zh
        st, hot = self._req_json("GET", f"/api/ops/hot-facets?q={quote('套房')}&limit=30")
        self.assertEqual(st, 200)
        self.assertEqual(len(hot["series"]), 1)
        self.assertEqual(hot["series"][0]["label"], "脅迫スイートルーム")
        self.assertEqual(hot["series"][0]["label_zh"], "脅迫套房")

        # 2. 搜尋結果回傳 series_zh
        st, res = self._req_json("GET", f"/api/search?stock=all&series={quote('脅迫スイートルーム')}")
        self.assertEqual(st, 200)
        self.assertEqual(res["series_zh"], "脅迫套房")

        # 3. 作品詳情回傳 video.series_zh
        st, det = self._req_json("GET", f"/api/videos/{target_vid}")
        self.assertEqual(st, 200)
        self.assertEqual(det["video"]["series"], "脅迫スイートルーム")
        self.assertEqual(det["video"]["series_zh"], "脅迫套房")

    def test_favorite_toggle_and_locked_filter(self) -> None:
        conn = connect_db(self.db_path)
        try:
            row = conn.execute(
                "SELECT video_id, updated_at FROM videos ORDER BY video_id LIMIT 1"
            ).fetchone()
            target_vid = int(row["video_id"])
            orig_updated_at = row["updated_at"]
            conn.execute(
                "UPDATE videos SET is_metadata_locked = 1 WHERE video_id = ?",
                (target_vid,),
            )
            conn.commit()
        finally:
            conn.close()

        # 1. 已鎖定篩選膠囊
        st, locked_res = self._req_json("GET", "/api/search?stock=all&is_locked=1")
        self.assertEqual(st, 200)
        self.assertEqual(locked_res["total"], 1)
        self.assertEqual(locked_res["items"][0]["video_id"], target_vid)
        self.assertFalse(locked_res["items"][0]["is_favorite"])

        # 2. 即使已鎖定 metadata 仍可切換我的最愛，且不改動 updated_at
        st, fav_on = self._req_json("POST", f"/api/videos/{target_vid}/favorite", {"is_favorite": True})
        self.assertEqual(st, 200)
        self.assertTrue(fav_on["is_favorite"])
        self.assertIsNotNone(fav_on["favorited_at"])

        st, det_on = self._req_json("GET", f"/api/videos/{target_vid}")
        self.assertEqual(st, 200)
        self.assertTrue(det_on["video"]["is_favorite"])
        self.assertIsNotNone(det_on["video"]["favorited_at"])
        self.assertEqual(det_on["video"]["updated_at"], orig_updated_at)

        # 3. 我的最愛篩選膠囊
        st, fav_res = self._req_json("GET", "/api/search?stock=all&is_favorite=1")
        self.assertEqual(st, 200)
        self.assertEqual(fav_res["total"], 1)
        self.assertEqual(fav_res["items"][0]["video_id"], target_vid)
        self.assertTrue(fav_res["items"][0]["is_favorite"])

        # 4. 唯讀模式：查詢可用（200）、寫入禁止（403）
        ro_server = create_server(
            host="127.0.0.1",
            port=0,
            settings=self.settings,
            static_dir=self.tmp_dir / "dist",
            logger=self.logger,
            readonly=True,
        )
        ro_url = f"http://127.0.0.1:{ro_server.server_port}"
        threading.Thread(target=ro_server.serve_forever, daemon=True).start()
        try:
            with urlopen(f"{ro_url}/api/search?stock=all&is_favorite=1&is_locked=1", timeout=5) as r:
                ro_res = json.loads(r.read().decode("utf-8"))
                self.assertEqual(ro_res["total"], 1)
            req = Request(
                f"{ro_url}/api/videos/{target_vid}/favorite",
                data=json.dumps({"is_favorite": False}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(HTTPError) as ctx:
                urlopen(req, timeout=5)
            self.assertEqual(ctx.exception.code, 403)
        finally:
            ro_server.shutdown()
            ro_server.server_close()

        # 5. 取消收藏
        st, fav_off = self._req_json("POST", f"/api/videos/{target_vid}/favorite", {"is_favorite": False})
        self.assertEqual(st, 200)
        self.assertFalse(fav_off["is_favorite"])
        self.assertIsNone(fav_off["favorited_at"])


if __name__ == "__main__":
    unittest.main()
