"""來源解析、補完鎖定保護、封面雙軌存放與下載查詢測試。"""

from __future__ import annotations

import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from eva.core.db import connect_db
from eva.core.eva_writer import EvaWriter
from eva.core.logger import EvaLogger
from eva.core.settings import EvaSettings
from eva.services.downloader import query_best_magnets, run_download
from eva.services.enricher import run_enrich
from eva.sources.base import EnrichResult, ParsedMagnet, ParsedMetadata
from eva.sources.jav_pilot import build_enrich_result
from eva.sources.javbus import parse_javbus_html

REAL_DB_PATH = Path("/vol1/1000/Share/AGY/Eva/data/mv.db")


def _extract_schema_sql() -> str:
    src = connect_db(REAL_DB_PATH, read_only=True)
    try:
        parts = []
        for t in ("table", "index", "view", "trigger"):
            for (sql,) in src.execute(
                """
                SELECT sql FROM sqlite_master
                WHERE type = ? AND sql IS NOT NULL
                  AND name NOT LIKE 'sqlite_%'
                  AND name NOT LIKE '%_fts_%'
                ORDER BY name
                """,
                (t,),
            ):
                parts.append(sql + ";")
        return "\n".join(parts)
    finally:
        src.close()


class _FakeSource:
    source_name = "jav_pilot"

    def __init__(self, mapping: dict[str, EnrichResult]) -> None:
        self.mapping = mapping

    def fetch_by_code(self, canonical_code: str, *, fetch_magnets: bool = False) -> EnrichResult | None:
        return self.mapping.get(canonical_code)


def _make_settings(root: Path) -> EvaSettings:
    avs = root / "AVS"
    avs.mkdir(parents=True, exist_ok=True)
    return EvaSettings(
        env_file=None,
        db_path=root / "mv.db",
        backup_dir=root / "backups",
        avs_root=avs,
        avs_smb_unc=r"\\spa\JCD\AVS",
        avs_macos_smb="smb://spa/JCD/AVS",
        cover_dir=root / "covers",
        thumb_cache_dir=root / "thumbs",
        dedup_quarantine_dir=avs / ".eva_dedup_quarantine",
        scan_alpha_only=True,
        busy_timeout_ms=5000,
        jav_pilot_base_url="http://127.0.0.1:1",
        jav_pilot_env_path=None,
        jav_pilot_username="",
        jav_pilot_password="",
        dl_env_path=None,
        mcp_config_path=None,
        aria2_rpc_url="http://127.0.0.1:6800/jsonrpc",
        aria2_rpc_secret="tok1234",
        aria2_download_dir="/downloads",
        lite115_mcp_url="http://127.0.0.1:11510/mcp-server",
        lite115_auth_header="Bearer abcdef",
        lite115_save_dir_id="0",
        request_delay_sec=0.0,
    )


class TestSourcesEnricherDownloader(unittest.TestCase):
    def test_build_enrich_result_from_jav_pilot_payload(self) -> None:
        res_item = {
            "code": "ABF-129",
            "title": "俺の従順ペット候補生 07",
            "release_date": "2024-08-02",
            "actors": ["鈴の家りん"],
            "cover": {"url": "https://www.javbus.com/pics/thumb/ar0p.jpg"},
            "sources": [
                {
                    "detail_url": "https://www.javbus.com/ABF-129",
                    "details": {
                        "directors": [{"label": "監督A"}],
                        "makers": [{"label": "プレステージ"}],
                        "series": [{"label": "俺の従順ペット候補生"}],
                        "actors": [{"label": "鈴の家りん"}],
                    },
                    "images": [{"url": "https://www.javbus.com/pics/thumb/ar0p.jpg"}],
                },
                {
                    "detail_url": "https://javdb.com/v/ZNXEPP",
                    "details": {"rating": {"value": 4.28, "votes": 1333}},
                    "images": [{"url": "https://c0.jdbstatic.com/covers/zn/ZNXEPP.jpg"}],
                },
            ],
            "magnets": [
                {
                    "info_hash": "a" * 40,
                    "magnet": "magnet:?xt=urn:btih:" + "a" * 40 + "&dn=ABF-129_LTX",
                    "size": "8.5 GB",
                }
            ],
        }
        er = build_enrich_result("javbus", "ABF-129", [res_item])
        self.assertEqual(er.metadata.maker, "プレステージ")
        self.assertEqual(er.metadata.director, "監督A")
        self.assertEqual(er.metadata.series, "俺の従順ペット候補生")
        self.assertEqual(er.metadata.rating, 4.28)
        self.assertEqual(er.metadata.votes, 1333)
        self.assertEqual(er.metadata.cover_url, "https://c0.jdbstatic.com/covers/zn/ZNXEPP.jpg")
        self.assertEqual(len(er.magnets), 1)
        self.assertEqual(er.magnets[0].is_ltx, 1)
        self.assertEqual(er.magnets[0].is_uncensored, 1)

    def test_parse_javbus_html(self) -> None:
        html = """
        <html><body>
        <h3>ABF-129 測試標題</h3>
        <a class="bigImage" href="/pics/cover/ar0p_b.jpg"></a>
        <p><span class="header">發行日期:</span> 2024-08-02</p>
        <p><span class="header">導演:</span> <a href="/d/1">名導演</a></p>
        <p><span class="header">製作商:</span> <a href="/m/1">Prestige</a></p>
        <p><span class="header">系列:</span> <a href="/s/1">寵物系列</a></p>
        <div class="star-name"><a href="/star/1">鈴の家りん</a></div>
        </body></html>
        """
        meta = parse_javbus_html(html, "ABF-129", "https://www.javbus.com/ABF-129")
        assert meta is not None
        self.assertEqual(meta.title, "測試標題")
        self.assertEqual(meta.release_date, "2024-08-02")
        self.assertEqual(meta.director, "名導演")
        self.assertEqual(meta.maker, "Prestige")
        self.assertEqual(meta.series, "寵物系列")
        self.assertEqual(meta.actors, ["鈴の家りん"])
        self.assertEqual(meta.cover_url, "https://www.javbus.com/pics/cover/ar0p_b.jpg")

    def test_enrich_metadata_lock_and_dual_cover_paths(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            st = _make_settings(root)
            conn = connect_db(st.db_path)
            conn.executescript(_extract_schema_sql())
            conn.execute(
                "INSERT INTO storage_roots (root_code, display_name, nas_linux_path, is_active, is_legacy) VALUES ('JCD_AVS', 'JCD', ?, 1, 0)",
                (str(st.avs_root),),
            )
            conn.commit()
            jcd_id = int(conn.execute("SELECT root_id FROM storage_roots WHERE root_code='JCD_AVS'").fetchone()[0])
            conn.close()

            with EvaWriter(st.db_path) as w:
                vid_stock, _ = w.find_or_create_coded_video("ABF-129", metadata_source="test")
                w.upsert_media_file_and_location(
                    video_id=vid_stock,
                    storage_root_id=jcd_id,
                    relative_path="A/ABF/ABF-129/ABF-129.mp4",
                    size_bytes=1000,
                )
                vid_locked, _ = w.find_or_create_coded_video(
                    "LOCK-001", title="人工鎖定標題", lock_metadata=True, metadata_source="manual"
                )

            fake_map = {
                "ABF-129": EnrichResult(
                    metadata=ParsedMetadata(
                        source="javbus", raw_code="ABF-129", title="補齊標題",
                        release_date="2024-08-02", maker="Prestige", actors=["鈴の家りん"],
                        cover_url="https://example.com/abf129.jpg",
                    ),
                    magnets=[
                        ParsedMagnet(
                            info_hash="b" * 40,
                            magnet_uri="magnet:?xt=urn:btih:" + "b" * 40 + "&dn=ABF-129_LTX",
                            dn="ABF-129_LTX",
                            size_text="9.0 GB",
                            size_bytes=9_000_000_000,
                            is_ltx=1,
                            is_uncensored=1,
                        )
                    ],
                ),
                "LOCK-001": EnrichResult(
                    metadata=ParsedMetadata(
                        source="javbus", raw_code="LOCK-001", title="不得覆蓋",
                        cover_url="https://example.com/lock001.jpg",
                    )
                ),
            }

            def fake_dl(client, url, dst_path, referer=None, min_bytes=25000, min_width=400):
                dst_path.parent.mkdir(parents=True, exist_ok=True)
                data = b"\xff\xd8\xff" + b"X" * 30000
                dst_path.write_bytes(data)
                return True, len(data), ".jpg (800x538)"

            buf = io.StringIO()
            logger = EvaLogger(stream=buf)
            with (
                patch("eva.services.enricher.build_enrich_sources", return_value=[_FakeSource(fake_map)]),
                patch("eva.services.enricher.download_and_validate_cover", side_effect=fake_dl),
            ):
                rep = run_enrich(st, logger, want_metadata=True, want_cover=True, only_missing_any=True)

            self.assertEqual(rep.covers_downloaded, 2)
            self.assertEqual(rep.skipped_locked, 1)
            # 冷熱分離：無論在庫或無庫存，封面一律寫入本機 EVA_COVERS (settings.cover_dir)，絕不寫入 SPA JCD_AVS
            self.assertTrue((st.cover_dir / "A/ABF/ABF-129/ABF-129-cover.jpg").exists())
            self.assertTrue((st.cover_dir / "L/LOCK/LOCK-001/LOCK-001-cover.jpg").exists())
            self.assertFalse((st.avs_root / "A/ABF/ABF-129/ABF-129-cover.jpg").exists())

            conn = connect_db(st.db_path, read_only=True)
            try:
                r1 = conn.execute("SELECT title, maker FROM videos WHERE video_id=?", (vid_stock,)).fetchone()
                self.assertEqual(r1["title"], "補齊標題")
                self.assertEqual(r1["maker"], "Prestige")
                r2 = conn.execute("SELECT title FROM videos WHERE video_id=?", (vid_locked,)).fetchone()
                self.assertEqual(r2["title"], "人工鎖定標題")
            finally:
                conn.close()

            # 驗證 magnet 與 download --dry-run
            buf2 = io.StringIO()
            log2 = EvaLogger(stream=buf2)
            self.assertEqual(query_best_magnets(st, log2, "id:ABF-129"), 0)
            self.assertIn("庫存=在庫", buf2.getvalue())
            self.assertIn("LTX=Yes", buf2.getvalue())
            self.assertEqual(run_download(st, log2, "id:ABF-129", "115lite", dry_run=True), 0)
            self.assertEqual(run_download(st, log2, "id:ABF-129", "aria2", dry_run=True), 0)

    def test_upgrade_cover_url_and_dimension_validation(self) -> None:
        import struct
        from eva.sources.common import get_image_dimensions, is_valid_image_bytes, upgrade_cover_url

        self.assertEqual(
            upgrade_cover_url("https://www.javbus.com/pics/thumb/ar0p.jpg"),
            "https://www.javbus.com/pics/cover/ar0p_b.jpg",
        )
        self.assertEqual(
            upgrade_cover_url("https://c0.jdbstatic.com/covers/pq/PQX9a.jpg"),
            "https://c0.jdbstatic.com/covers/pq/PQX9a.jpg",
        )
        self.assertEqual(
            upgrade_cover_url("https://c0.jdbstatic.com/thumbs/vg/Vg0dq.jpg"),
            "https://c0.jdbstatic.com/covers/vg/Vg0dq.jpg",
        )

        # 建立最小有效 JPEG header (SOF0) 驗證解析度
        def fake_jpeg(w: int, h: int, pad: int = 30000) -> bytes:
            sof0 = b"\xff\xc0" + struct.pack(">HBHH", 11, 8, h, w) + b"\x01\x01\x11\x00"
            return b"\xff\xd8" + sof0 + b"\xff\xd9" + (b"\x00" * pad)

        small_thumb = fake_jpeg(147, 200, pad=15000)
        self.assertEqual(get_image_dimensions(small_thumb), (147, 200))
        ok_small, reason = is_valid_image_bytes(small_thumb, min_bytes=5000, min_width=400)
        self.assertFalse(ok_small)
        self.assertIn("147x200", reason)

        big_cover = fake_jpeg(800, 538, pad=30000)
        self.assertEqual(get_image_dimensions(big_cover), (800, 538))
        ok_big, ext = is_valid_image_bytes(big_cover, min_bytes=25000, min_width=400)
        self.assertTrue(ok_big)
        self.assertEqual(ext, ".jpg")

        # FC2 縮圖自動升級原圖
        self.assertEqual(
            upgrade_cover_url("https://contents-thumbnail2.fc2.com/w276/storage200000.contents.fc2.com/file/1/2.jpg"),
            "https://storage200000.contents.fc2.com/file/1/2.jpg",
        )

    def test_fc2db_parsers(self) -> None:
        from eva.sources.fc2db import extract_fc2_id, parse_fc2_official_html, parse_fc2cmadb_html

        self.assertEqual(extract_fc2_id("FC2-PPV-952551"), "952551")
        self.assertEqual(extract_fc2_id("FC2-724769"), "724769")
        self.assertIsNone(extract_fc2_id("ABP-408"))

        sample_cmadb = (
            '{"title":"測試FC2標題","video_id":952551,"release_date":"2018-10-12",'
            '"image_url":"https:\\/\\/contents-thumbnail2.fc2.com\\/w276\\/storage12000.contents.fc2.com\\/file\\/1\\/a.jpg",'
            '"writer":{"name":"測試賣家"},"actresses":[{"name":"女優A"}]}'
        )
        m1 = parse_fc2cmadb_html(sample_cmadb, "FC2-PPV-952551", "https://fc2cmadb.com/articles/952551")
        assert m1 is not None
        self.assertEqual(m1.title, "測試FC2標題")
        self.assertEqual(m1.release_date, "2018-10-12")
        self.assertEqual(m1.maker, "測試賣家")
        self.assertEqual(m1.actors, ["女優A"])
        self.assertEqual(m1.cover_url, "https://storage12000.contents.fc2.com/file/1/a.jpg")

        sample_off = (
            '<meta property="og:title" content="FC2-PPV-952551 官方標題">'
            '<meta property="og:image" content="https://storage12000.contents.fc2.com/file/1/b.jpg">'
            '<span>2018/10/12</span> by <a href="/u/1">官方賣家</a>'
        )
        m2 = parse_fc2_official_html(sample_off, "FC2-PPV-952551", "https://adult.contents.fc2.com/article/952551/")
        assert m2 is not None
        self.assertEqual(m2.title, "官方標題")
        self.assertEqual(m2.release_date, "2018-10-12")
        self.assertEqual(m2.maker, "官方賣家")
        self.assertEqual(m2.cover_url, "https://storage12000.contents.fc2.com/file/1/b.jpg")

        # 驗證 build_enrich_result 會剝離 [FC2-PPV-...] 前綴且 FC2 偏好 img.fc2db.net 封面
        er_fc2 = build_enrich_result(
            "jav_pilot",
            "FC2-PPV-4668947",
            [
                {
                    "code": "FC2-PPV-4668947",
                    "title": "[FC2-PPV-4668947] 測試純淨標題",
                    "cover": {"url": "https://c0.jdbstatic.com/thumbs/xx/abc.jpg"},
                    "sources": [
                        {
                            "detail_url": "https://fc2db.net/work/4668947/",
                            "images": [
                                {"url": "https://img.fc2db.net/wp-content/uploads/2025/12/4668947.webp"}
                            ],
                        }
                    ],
                }
            ],
        )
        self.assertEqual(er_fc2.metadata.title, "測試純淨標題")
        self.assertEqual(
            er_fc2.metadata.cover_url,
            "https://img.fc2db.net/wp-content/uploads/2025/12/4668947.webp",
        )

    def test_submit_single_magnet_aria2_and_115lite(self) -> None:
        import json
        from eva.services.downloader import submit_single_magnet

        with tempfile.TemporaryDirectory() as tmp:
            st = _make_settings(Path(tmp))
            st.aria2_rpc_url = "http://127.0.0.1:6800/jsonrpc"
            st.aria2_rpc_secret = "dummy-secret"
            st.aria2_download_dir = "/downloads"
            st.lite115_mcp_url = "http://127.0.0.1:11510/mcp-server"
            st.lite115_auth_header = "Bearer dummy-token"
            st.lite115_save_dir_id = "0"

            magnet = "magnet:?xt=urn:btih:0123456789abcdef0123456789abcdef01234567"

            class _FakeResp:
                def __init__(self, body: bytes, sid: str | None = None):
                    self._body = body
                    self.headers = {"Mcp-Session-Id": sid} if sid else {}

                def read(self) -> bytes:
                    return self._body

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

            # Aria2 JSON-RPC
            with patch(
                "eva.services.downloader.urllib.request.urlopen",
                return_value=_FakeResp(json.dumps({"jsonrpc": "2.0", "id": "eva-web", "result": "abc123gid"}).encode("utf-8")),
            ):
                res_a = submit_single_magnet(st, tool="aria2", magnet_uri=magnet, code="ABP-001")
                self.assertTrue(res_a["ok"])
                self.assertEqual(res_a["tool"], "aria2")
                self.assertEqual(res_a["gid"], "abc123gid")

            # 115lite MCP
            mcp_replies = [
                _FakeResp(json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}}).encode("utf-8"), sid="sid-1"),
                _FakeResp(b""),
                _FakeResp(json.dumps({"jsonrpc": "2.0", "id": 2, "result": {"content": []}}).encode("utf-8")),
            ]
            with patch(
                "eva.services.downloader.urllib.request.urlopen",
                side_effect=mcp_replies,
            ):
                res_l = submit_single_magnet(st, tool="115lite", magnet_uri=magnet, code="ABP-001")
                self.assertTrue(res_l["ok"])
                self.assertEqual(res_l["tool"], "115lite")

            with self.assertRaises(ValueError):
                submit_single_magnet(st, tool="unknown", magnet_uri=magnet)
            with self.assertRaises(ValueError):
                submit_single_magnet(st, tool="aria2", magnet_uri="https://example.com/not-magnet")


if __name__ == "__main__":
    unittest.main()
