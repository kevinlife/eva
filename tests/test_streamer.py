"""線上播放（串流）、HTTP 206 Range、media_streams 編碼快取與唯讀 403 防護單元測試。"""

from __future__ import annotations

import json
import os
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
from eva.services.streamer import (
    _HlsSession,
    _build_ffmpeg_command,
    decide_play_strategy,
    normalize_quality,
    normalize_start_sec,
    parse_ffprobe_payload,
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
              AND name NOT IN ('transfer_jobs', 'media_streams')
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


class TestStreamer(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "mv.db"
        self.avs_root = self.tmp_dir / "avs"
        self.cover_dir = self.tmp_dir / "covers"
        self.log_dir = self.tmp_dir / "logs"
        self.hls_dir = self.tmp_dir / "hls"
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
            stream_log_dir=self.log_dir,
            hls_tmp_dir=self.hls_dir,
            max_transcode_sessions=2,
            ffmpeg_hwaccel="auto",
        )

        # 建立測試實體檔案
        self.mp4_path = self.avs_root / "S/SNOS/SNOS-535/SNOS-535.mp4"
        self.mp4_path.parent.mkdir(parents=True, exist_ok=True)
        self.mp4_payload = bytes([i % 256 for i in range(4096)])
        self.mp4_path.write_bytes(self.mp4_payload)

        self.iso_path = self.avs_root / "I/ISOX/ISOX-001/ISOX-001.iso"
        self.iso_path.parent.mkdir(parents=True, exist_ok=True)
        self.iso_path.write_bytes(b"ISO_DUMMY" * 100)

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
            self.vid1, _ = w.find_or_create_coded_video("SNOS-535", title="串流測試片")
            self.fid_mp4, _ = w.upsert_media_file_and_location(
                video_id=self.vid1,
                storage_root_id=jcd_rid,
                relative_path="S/SNOS/SNOS-535/SNOS-535.mp4",
                size_bytes=len(self.mp4_payload),
                asset_type="video",
                is_primary=1,
            )
            self.vid_iso, _ = w.find_or_create_coded_video("ISOX-001", title="光碟映像片")
            self.fid_iso, _ = w.upsert_media_file_and_location(
                video_id=self.vid_iso,
                storage_root_id=jcd_rid,
                relative_path="I/ISOX/ISOX-001/ISOX-001.iso",
                size_bytes=self.iso_path.stat().st_size,
                asset_type="video",
                is_primary=1,
            )
            self.vid_miss, _ = w.find_or_create_coded_video("MISS-001", title="離線缺檔片")
            self.fid_miss, _ = w.upsert_media_file_and_location(
                video_id=self.vid_miss,
                storage_root_id=jcd_rid,
                relative_path="M/MISS/MISS-001/MISS-001.mp4",
                size_bytes=1234,
                asset_type="video",
                is_primary=1,
            )
        rebuild_all_fts(conn)
        conn.commit()
        conn.close()

        static_dir = self.tmp_dir / "dist"
        static_dir.mkdir(exist_ok=True)
        (static_dir / "index.html").write_text("<html></html>", encoding="utf-8")
        self.logger = EvaLogger(program="test-streamer", min_level="error")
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

    def test_decide_play_strategy_matrix(self) -> None:
        self.assertEqual(
            decide_play_strategy(".mp4", {"video_codec": "h264", "pix_fmt": "yuv420p", "audio_codec": "aac"}),
            "direct",
        )
        self.assertEqual(
            decide_play_strategy(".mp4", {"video_codec": "hevc", "pix_fmt": "yuv420p10le", "audio_codec": "aac"}),
            "direct",
        )
        self.assertEqual(
            decide_play_strategy(".webm", {"video_codec": "vp9", "audio_codec": "opus"}),
            "direct",
        )
        # 4K MKV H.264 -> 無損 Remux HLS
        self.assertEqual(
            decide_play_strategy(".mkv", {"video_codec": "h264", "pix_fmt": "yuv420p", "audio_codec": "aac"}),
            "remux_hls",
        )
        # MP4 + AC3 -> Remux HLS 僅轉音訊
        self.assertEqual(
            decide_play_strategy(".mp4", {"video_codec": "h264", "pix_fmt": "yuv420p", "audio_codec": "ac3"}),
            "remux_hls",
        )
        # AVI MPEG4 -> GPU 優先 / CPU 降級
        self.assertEqual(
            decide_play_strategy(".avi", {"video_codec": "mpeg4", "audio_codec": "mp3"}, hwaccel_mode="auto", vaapi_ready=True),
            "transcode_gpu_hls",
        )
        self.assertEqual(
            decide_play_strategy(".avi", {"video_codec": "mpeg4", "audio_codec": "mp3"}, hwaccel_mode="auto", vaapi_ready=False),
            "transcode_cpu_hls",
        )
        self.assertEqual(
            decide_play_strategy(".wmv", {"video_codec": "wmv3", "audio_codec": "wmav2"}, hwaccel_mode="cpu", vaapi_ready=True),
            "transcode_cpu_hls",
        )
        # ISO 與無視訊軌 -> unsupported
        self.assertEqual(decide_play_strategy(".iso", {"video_codec": "mpeg2video"}), "unsupported")
        self.assertEqual(decide_play_strategy(".mp4", {"video_codec": ""}), "unsupported")

    def test_probe_cache_hit_and_invalidation_and_logs(self) -> None:
        svc = self.server.service
        probe_calls = 0

        def _fake_probe(_p: Path) -> dict:
            nonlocal probe_calls
            probe_calls += 1
            return {
                "format": {"format_name": "mov,mp4", "duration": "123.45", "bit_rate": "5000000"},
                "streams": [
                    {
                        "codec_type": "video",
                        "codec_name": "h264",
                        "profile": "High",
                        "pix_fmt": "yuv420p",
                        "width": 1920,
                        "height": 1080,
                        "avg_frame_rate": "30000/1001",
                    },
                    {"codec_type": "audio", "codec_name": "aac", "channels": 2, "sample_rate": "48000"},
                ],
            }

        # 第一次探測寫入快取
        res1 = svc.create_play_session(self.fid_mp4, probe_runner=_fake_probe, vaapi_ready=False)
        self.assertTrue(res1["playable"])
        self.assertEqual(res1["strategy"], "direct")
        self.assertFalse(res1["cache_hit"])
        self.assertEqual(probe_calls, 1)

        # 第二次命中快取，不再呼叫 ffprobe
        res2 = svc.create_play_session(self.fid_mp4, probe_runner=_fake_probe, vaapi_ready=False)
        self.assertTrue(res2["cache_hit"])
        self.assertEqual(probe_calls, 1)

        # 檔案大小/mtime 變更 -> 自動失效重測
        self.mp4_payload = self.mp4_payload + b"NEWBYTES"
        self.mp4_path.write_bytes(self.mp4_payload)
        os.utime(self.mp4_path, (self.mp4_path.stat().st_atime, self.mp4_path.stat().st_mtime + 2))
        res3 = svc.create_play_session(self.fid_mp4, probe_runner=_fake_probe, vaapi_ready=False)
        self.assertFalse(res3["cache_hit"])
        self.assertEqual(probe_calls, 2)

        # get_video_detail 應附上 stream_info
        det = svc.get_video_detail(self.vid1)
        assert det is not None
        vf = [f for f in det["media_files"] if f["file_id"] == self.fid_mp4][0]
        self.assertIsNotNone(vf["stream_info"])
        self.assertEqual(vf["stream_info"]["video_codec"], "h264")
        self.assertEqual(vf["stream_info"]["height"], 1080)

        # ISO 不支援且寫入純文字日誌（非 JSON）
        iso_res = svc.create_play_session(self.fid_iso, probe_runner=_fake_probe, vaapi_ready=False)
        self.assertFalse(iso_res["playable"])
        self.assertEqual(iso_res["strategy"], "unsupported")
        self.assertIsNotNone(iso_res["log_file"])

        # 缺檔也回報不支援並寫日誌
        miss_res = svc.create_play_session(self.fid_miss, probe_runner=_fake_probe, vaapi_ready=False)
        self.assertFalse(miss_res["playable"])
        self.assertIn("未掛載", miss_res["reason"])

        log_files = list(self.log_dir.glob("eva_stream_*.log"))
        self.assertEqual(len(log_files), 1)
        log_text = log_files[0].read_text(encoding="utf-8")
        self.assertIn("ISOX-001.iso", log_text)
        self.assertIn("MISS-001.mp4", log_text)
        self.assertNotIn("{", log_text)

    def test_http_206_range_and_readonly_403(self) -> None:
        # 206 中段 Range
        req = Request(
            f"{self.base_url}/api/media/{self.fid_mp4}/stream",
            headers={"Range": "bytes=100-199"},
        )
        with urlopen(req, timeout=5) as resp:
            self.assertEqual(resp.status, 206)
            self.assertEqual(resp.headers.get("Accept-Ranges"), "bytes")
            self.assertEqual(resp.headers.get("Content-Range"), f"bytes 100-199/{len(self.mp4_payload)}")
            self.assertEqual(resp.read(), self.mp4_payload[100:200])

        # 206 尾段 Range
        req_tail = Request(
            f"{self.base_url}/api/media/{self.fid_mp4}/stream",
            headers={"Range": "bytes=-16"},
        )
        with urlopen(req_tail, timeout=5) as resp:
            self.assertEqual(resp.status, 206)
            self.assertEqual(resp.read(), self.mp4_payload[-16:])

        # 非法 Range -> 416
        req_bad = Request(
            f"{self.base_url}/api/media/{self.fid_mp4}/stream",
            headers={"Range": "bytes=999999-1000000"},
        )
        with self.assertRaises(HTTPError) as ctx:
            urlopen(req_bad, timeout=5)
        self.assertEqual(ctx.exception.code, 416)

        # 唯讀模式下所有串流端點強制 403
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
            for method, path, body in [
                ("POST", f"/api/media/{self.fid_mp4}/play-session", {}),
                ("GET", f"/api/media/{self.fid_mp4}/stream", None),
                ("GET", "/api/stream/str_0123456789ab/index.m3u8", None),
                ("POST", "/api/stream/str_0123456789ab/heartbeat", {}),
                ("DELETE", "/api/stream/str_0123456789ab", None),
            ]:
                data = json.dumps(body).encode("utf-8") if body is not None else None
                headers = {"Content-Type": "application/json"} if data is not None else {}
                r = Request(ro_base + path, data=data, headers=headers, method=method)
                with self.assertRaises(HTTPError) as ectx:
                    urlopen(r, timeout=5)
                self.assertEqual(ectx.exception.code, 403, f"預期 {method} {path} 回傳 403")
        finally:
            ro_srv.shutdown()
            ro_srv.server_close()

    def test_parse_ffprobe_payload(self) -> None:
        parsed = parse_ffprobe_payload(
            {
                "format": {"format_name": "matroska,webm", "duration": "3600.5", "bit_rate": "10835000"},
                "streams": [
                    {
                        "codec_type": "video",
                        "codec_name": "H264",
                        "profile": "High",
                        "pix_fmt": "yuv420p",
                        "width": 3840,
                        "height": 2160,
                        "avg_frame_rate": "60/1",
                    },
                    {"codec_type": "audio", "codec_name": "AAC", "channels": 2, "sample_rate": "48000"},
                ],
            }
        )
        self.assertEqual(parsed["video_codec"], "h264")
        self.assertEqual(parsed["width"], 3840)
        self.assertEqual(parsed["fps"], 60.0)
        self.assertEqual(parsed["bitrate_kbps"], 10835)
        self.assertEqual(parsed["audio_sample_rate"], 48000)

    def test_detail_includes_root_mounted_status(self) -> None:
        import shutil
        from eva.api.service import EvaService

        svc = EvaService(self.settings, readonly=False)
        # 1. 首次查詢建立快照，在線狀態為 True
        detail = svc.get_video_detail(self.vid1)
        self.assertIsNotNone(detail)
        vid_files = [f for f in detail["media_files"] if f["asset_type"] == "video"]
        self.assertTrue(len(vid_files) > 0)
        self.assertTrue(vid_files[0]["root_mounted"])

        # 2. 移除實體目錄後，未按下「掛載狀態檢測」前應維持快照結果（不即時探測）
        shutil.rmtree(self.avs_root)
        detail_cached = svc.get_video_detail(self.vid1)
        self.assertTrue([f for f in detail_cached["media_files"] if f["asset_type"] == "video"][0]["root_mounted"])

        # 3. 模擬離線開關（僅記憶體覆寫）應即時影響詳情頁 root_mounted
        ov_sim = svc.set_mount_override("JCD_AVS", False)
        jcd_sim = next(r for r in ov_sim["storage_roots"] if r["root_code"] == "JCD_AVS")
        self.assertFalse(jcd_sim["mounted"])
        self.assertTrue(jcd_sim["simulated"])
        detail_sim = svc.get_video_detail(self.vid1)
        self.assertFalse([f for f in detail_sim["media_files"] if f["asset_type"] == "video"][0]["root_mounted"])

        # 4. 執行「掛載狀態檢測」後清除模擬狀態，並反映實體目錄已離線
        svc.refresh_mount_snapshot(clear_overrides=True)
        ov_real = svc.get_overview_stats()
        jcd_real = next(r for r in ov_real["storage_roots"] if r["root_code"] == "JCD_AVS")
        self.assertFalse(jcd_real["mounted"])
        self.assertFalse(jcd_real["simulated"])
        self.assertIsNotNone(ov_real.get("mount_checked_at"))
        detail_offline = svc.get_video_detail(self.vid1)
        self.assertFalse([f for f in detail_offline["media_files"] if f["asset_type"] == "video"][0]["root_mounted"])

    def test_quality_presets_and_ffmpeg_command_builder(self) -> None:
        self.assertEqual(normalize_quality(None), "original")
        self.assertEqual(normalize_quality("720P"), "720p")
        self.assertEqual(normalize_quality(" 480p "), "480p")
        with self.assertRaises(ValueError):
            normalize_quality("1080p")

        self.assertEqual(normalize_start_sec(None), 0.0)
        self.assertEqual(normalize_start_sec(-12), 0.0)
        self.assertEqual(normalize_start_sec(125.678, duration_sec=300), 125.68)
        self.assertEqual(normalize_start_sec(299.5, duration_sec=300), 298.0)
        with self.assertRaises(ValueError):
            normalize_start_sec("abc")
        with self.assertRaises(ValueError):
            normalize_start_sec(float("inf"))

        # GPU 720p（來源 1080p 需縮放 + VBR 碼率封頂 + -ss 在 -i 前）
        cmd_gpu = _build_ffmpeg_command(
            self.mp4_path,
            self.hls_dir,
            "transcode_gpu_hls",
            {"video_codec": "h264", "audio_codec": "aac", "height": 1080},
            quality="720p",
            start_sec=74.5,
        )
        self.assertLess(cmd_gpu.index("-ss"), cmd_gpu.index("-i"))
        self.assertEqual(cmd_gpu[cmd_gpu.index("-ss") + 1], "74.50")
        self.assertIn("format=nv12,hwupload,scale_vaapi=w=-2:h=720", cmd_gpu)
        self.assertIn("-rc_mode", cmd_gpu)
        self.assertEqual(cmd_gpu[cmd_gpu.index("-rc_mode") + 1], "VBR")
        self.assertEqual(cmd_gpu[cmd_gpu.index("-b:v") + 1], "2000k")
        self.assertEqual(cmd_gpu[cmd_gpu.index("-maxrate") + 1], "2600k")
        self.assertEqual(cmd_gpu[cmd_gpu.index("-bufsize") + 1], "4000k")
        self.assertEqual(cmd_gpu[cmd_gpu.index("-b:a") + 1], "128k")

        # CPU 720p 縮放 + VBV 封頂
        cmd_cpu = _build_ffmpeg_command(
            self.mp4_path,
            self.hls_dir,
            "transcode_cpu_hls",
            {"video_codec": "mpeg4", "audio_codec": "mp3", "height": 1080},
            quality="720p",
            start_sec=0,
        )
        self.assertNotIn("-ss", cmd_cpu)
        self.assertIn("scale=-2:720", cmd_cpu)
        self.assertEqual(cmd_cpu[cmd_cpu.index("-maxrate") + 1], "2600k")
        self.assertEqual(cmd_cpu[cmd_cpu.index("-bufsize") + 1], "4000k")
        self.assertEqual(cmd_cpu[cmd_cpu.index("-b:a") + 1], "128k")

        # 防升頻：來源 480p 選 480p 時不加 scale 濾鏡
        cmd_no_upscale_gpu = _build_ffmpeg_command(
            self.mp4_path,
            self.hls_dir,
            "transcode_gpu_hls",
            {"video_codec": "h264", "audio_codec": "aac", "height": 480},
            quality="480p",
        )
        self.assertIn("format=nv12,hwupload", cmd_no_upscale_gpu)
        self.assertNotIn("scale_vaapi", " ".join(cmd_no_upscale_gpu))
        cmd_no_upscale_cpu = _build_ffmpeg_command(
            self.mp4_path,
            self.hls_dir,
            "transcode_cpu_hls",
            {"video_codec": "mpeg4", "audio_codec": "mp3", "height": 480},
            quality="480p",
        )
        self.assertNotIn("-vf", cmd_no_upscale_cpu)

    def test_play_session_quality_validation_and_resume_echo(self) -> None:
        from collections import deque
        from unittest.mock import patch

        svc = self.server.service

        def _fake_probe(_p: Path) -> dict:
            return {
                "format": {"format_name": "mov,mp4", "duration": "3600.0", "bit_rate": "5000000"},
                "streams": [
                    {
                        "codec_type": "video",
                        "codec_name": "h264",
                        "profile": "High",
                        "pix_fmt": "yuv420p",
                        "width": 1920,
                        "height": 1080,
                        "avg_frame_rate": "30/1",
                    },
                    {"codec_type": "audio", "codec_name": "aac", "channels": 2, "sample_rate": "48000"},
                ],
            }

        # 非法畫質 -> HTTP 400
        req_bad = Request(
            f"{self.base_url}/api/media/{self.fid_mp4}/play-session",
            data=json.dumps({"quality": "2160p"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(HTTPError) as ctx:
            urlopen(req_bad, timeout=5)
        self.assertEqual(ctx.exception.code, 400)

        # original + start_sec=65 -> 回傳續播秒數且走 direct
        res_orig = svc.create_play_session(
            self.fid_mp4,
            quality="original",
            start_sec=65,
            probe_runner=_fake_probe,
            vaapi_ready=True,
        )
        self.assertTrue(res_orig["playable"])
        self.assertEqual(res_orig["strategy"], "direct")
        self.assertEqual(res_orig["quality"], "original")
        self.assertEqual(res_orig["start_sec"], 65.0)
        self.assertEqual(res_orig["mode_label"], "原畫直出")

        # 對 direct MP4 請求 720p -> 強制走轉碼且不覆寫 media_streams 原畫策略
        captured: dict[str, object] = {}

        class _DummyProc:
            def poll(self) -> None:
                return None

        def _fake_spawn(_self: object, meta: dict, _info: dict, strategy: str, *, quality: str = "original", start_sec: float = 0.0) -> tuple[_HlsSession, str]:
            captured["strategy"] = strategy
            captured["quality"] = quality
            captured["start_sec"] = start_sec
            return (
                _HlsSession(
                    session_id="str_abcdef012345",
                    file_id=int(meta["file_id"]),
                    video_id=int(meta["video_id"]),
                    filename=str(meta["filename"]),
                    strategy=strategy,
                    work_dir=self.hls_dir,
                    proc=_DummyProc(),  # type: ignore[arg-type]
                    stderr_tail=deque(),
                    created_at=0.0,
                    last_access=0.0,
                ),
                "",
            )

        with patch("eva.services.streamer.StreamManager._spawn_hls_process", new=_fake_spawn):
            res_720 = svc.create_play_session(
                self.fid_mp4,
                quality="720p",
                start_sec=120.5,
                probe_runner=_fake_probe,
                vaapi_ready=True,
            )
        self.assertTrue(res_720["playable"])
        self.assertEqual(res_720["strategy"], "transcode_gpu_hls")
        self.assertEqual(res_720["quality"], "720p")
        self.assertEqual(res_720["start_sec"], 120.5)
        self.assertEqual(res_720["mode_label"], "GPU 轉碼 · 720p")
        self.assertEqual(captured, {"strategy": "transcode_gpu_hls", "quality": "720p", "start_sec": 120.5})

        # 確認快取表仍保留原畫策略 direct
        conn = connect_db(self.db_path, read_only=True)
        try:
            row = conn.execute(
                "SELECT play_strategy FROM media_streams WHERE file_id = ?",
                (self.fid_mp4,),
            ).fetchone()
        finally:
            conn.close()
        self.assertEqual(row["play_strategy"], "direct")


if __name__ == "__main__":
    unittest.main()
