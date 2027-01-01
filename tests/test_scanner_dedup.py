"""掃描器與去重引擎整合測試（隔離暫存資料庫與檔案系統，絕不碰觸正式資料）。"""

from __future__ import annotations

import io
from pathlib import Path
import sqlite3
import tempfile
import unittest

from eva.core.db import connect_db
from eva.core.eva_writer import EvaWriter
from eva.core.logger import EvaLogger
from eva.core.settings import EvaSettings, ExtraRootConfig
from eva.services.cover_migrator import run_migrate_covers
from eva.services.dedup import _MIN_L1_BYTES, run_dedup
from eva.services.scanner import run_scan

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
        aria2_rpc_secret="",
        aria2_download_dir="/downloads",
        lite115_mcp_url="http://127.0.0.1:11510/mcp-server",
        lite115_auth_header="",
        lite115_save_dir_id="0",
    )


def _init_temp_db(settings: EvaSettings) -> dict[str, int]:
    conn = connect_db(settings.db_path)
    conn.executescript(_extract_schema_sql())
    conn.executemany(
        """
        INSERT INTO storage_roots (root_code, display_name, nas_linux_path, smb_unc_path, is_active, is_legacy)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        [
            ("JCD_AVS", "JCD 主庫", str(settings.avs_root), r"\\spa\JCD\AVS", 1, 0),
            ("CSD_VOL02", "CSD 池", str(settings.avs_root.parent / "CSD_EMPTY"), r"\\spa\CSD", 1, 0),
        ],
    )
    conn.commit()
    ids = {str(r["root_code"]): int(r["root_id"]) for r in conn.execute("SELECT root_code, root_id FROM storage_roots")}
    conn.close()
    return ids


class TestScannerAndDedup(unittest.TestCase):
    def test_scan_alpha_only_cross_pool_move_and_deleted_provenance(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            st = _make_settings(root)
            ids = _init_temp_db(st)

            # 準備 DB：一筆在 CSD_VOL02（稍後出現在 AVS/A/ABF/ABF-129）、一筆在 JCD_AVS 已刪除 html
            payload = b"video-data-" * 100
            with EvaWriter(st.db_path) as w:
                vid_csd, _ = w.find_or_create_coded_video("ABF-129", metadata_source="test")
                w.upsert_media_file_and_location(
                    video_id=vid_csd,
                    storage_root_id=ids["CSD_VOL02"],
                    relative_path="ABF/ABF-129/ABF-129.mp4",
                    size_bytes=len(payload),
                    asset_type="video",
                )
                vid_pse, _ = w.find_or_create_coded_video("ABP-003", title="測試片", metadata_source="test")
                w.upsert_media_file_and_location(
                    video_id=vid_pse,
                    storage_root_id=ids["JCD_AVS"],
                    relative_path="A/ABP/ABP-003/1132875.html",
                    size_bytes=123,
                    asset_type="html",
                )

            # 建立磁碟檔案：A/ABF/ABF-129/ABF-129.mp4 + 新封面 A/ABP/ABP-003/1132875L.jpg + 非英文字母 0/IGNORED/x.mp4
            f_moved = st.avs_root / "A/ABF/ABF-129/ABF-129.mp4"
            f_moved.parent.mkdir(parents=True, exist_ok=True)
            f_moved.write_bytes(payload)

            f_cover = st.avs_root / "A/ABP/ABP-003/1132875L.jpg"
            f_cover.parent.mkdir(parents=True, exist_ok=True)
            f_cover.write_bytes(b"\xff\xd8\xff" + b"0" * 6000)

            f_non_alpha = st.avs_root / "0/IGNORED/ignore.mp4"
            f_non_alpha.parent.mkdir(parents=True, exist_ok=True)
            f_non_alpha.write_bytes(b"ignored")

            logger = EvaLogger(stream=io.StringIO())
            rep_dry = run_scan(st, logger, dry_run=True)
            self.assertEqual(rep_dry.disk_files, 2)  # 排除 0/
            self.assertEqual(rep_dry.moved_cross_pool, 1)
            self.assertEqual(rep_dry.added_files, 1)
            self.assertEqual(rep_dry.marked_deleted, 1)

            rep = run_scan(st, logger, dry_run=False)
            self.assertEqual(rep.moved_cross_pool, 1)
            self.assertEqual(rep.added_files, 1)
            self.assertEqual(rep.marked_deleted, 1)

            conn = connect_db(st.db_path, read_only=True)
            try:
                # 確認 CSD_VOL02 -> JCD_AVS 為搬移（舊位置 moved_out 仍保留）
                states = {
                    (r["storage_root_id"], r["location_state"])
                    for r in conn.execute(
                        "SELECT storage_root_id, location_state FROM physical_locations WHERE video_id=? AND location_type='file'",
                        (vid_csd,),
                    )
                }
                self.assertIn((ids["CSD_VOL02"], "moved_out"), states)
                self.assertIn((ids["JCD_AVS"], "active"), states)
                # 確認已消失的 html 標記 deleted 且位置仍保留
                html_loc = conn.execute(
                    "SELECT location_state FROM physical_locations WHERE video_id=? AND relative_path='A/ABP/ABP-003/1132875.html'",
                    (vid_pse,),
                ).fetchone()
                self.assertEqual(html_loc["location_state"], "deleted")
                self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
            finally:
                conn.close()

    def test_dedup_l1_l2_delete_l3_report_and_l4_protected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            st = _make_settings(root)
            ids = _init_temp_db(st)

            # L1 完全同檔（>50MB）：使用稀疏檔寫入頭尾特徵避免耗時與空間
            def write_sparse(path: Path, header: bytes, tail: bytes, total: int = _MIN_L1_BYTES + 1024) -> None:
                path.parent.mkdir(parents=True, exist_ok=True)
                with open(path, "wb") as fh:
                    fh.write(header)
                    fh.seek(total - len(tail))
                    fh.write(tail)

            dup_main = st.avs_root / "A/AVOP/AVOP-004/AVOP-004.mp4"
            dup_sub = st.avs_root / "A/AVOP/AVOP-004_001/1203144.mp4"
            write_sparse(dup_main, b"SAME_HEAD_123456", b"SAME_TAIL_654321")
            write_sparse(dup_sub, b"SAME_HEAD_123456", b"SAME_TAIL_654321")

            # L2 _001 目錄含額外不同檔（需搬回主目錄，並移除空 _001）
            l2_extra = st.avs_root / "A/AVOP/AVOP-004_001/extra.jpg"
            l2_extra.write_bytes(b"\xff\xd8\xff" + b"1" * 100)

            # L3 同片多版本（不同內容：原版 vs _C 中字，預設僅報告不刪）
            l3_orig = st.avs_root / "A/ABP/ABP-041/ABP-041.avi"
            l3_c = st.avs_root / "A/ABP/ABP-041/ABP-041_C.mp4"
            write_sparse(l3_orig, b"ORIG_HEAD_AAAAAA", b"ORIG_TAIL_AAAAAA")
            write_sparse(l3_c, b"CSUB_HEAD_BBBBBB", b"CSUB_TAIL_BBBBBB")

            # L4 真分段（AVOP-405cd1 / cd2 + 408A / B / C），必須跳過保護
            for fn, tag in [
                ("AVOP-405cd1.mp4", b"P1"),
                ("AVOP-405cd2.mp4", b"P2"),
            ]:
                write_sparse(st.avs_root / "A/AVOP/AVOP-405" / fn, tag * 8, tag * 8)
            for fn, tag in [
                ("AVOP-408A.mp4", b"AA"),
                ("AVOP-408B.mp4", b"BB"),
                ("AVOP-408C.mp4", b"CC"),
            ]:
                write_sparse(st.avs_root / "A/AVOP/AVOP-408" / fn, tag * 8, tag * 8)

            # 登記進 DB
            with EvaWriter(st.db_path) as w:
                vid, _ = w.find_or_create_coded_video("AVOP-004", metadata_source="test")
                for p in (dup_main, dup_sub, l2_extra):
                    rel = str(p.relative_to(st.avs_root)).replace("\\", "/")
                    w.upsert_media_file_and_location(
                        video_id=vid,
                        storage_root_id=ids["JCD_AVS"],
                        relative_path=rel,
                        size_bytes=p.stat().st_size,
                    )

            logger = EvaLogger(stream=io.StringIO())
            rep_dry = run_dedup(st, logger, dry_run=True, mode="delete", levels=("L1", "L2"))
            self.assertEqual(len(rep_dry.l1_groups), 1)
            self.assertEqual(len(rep_dry.l2_plans), 1)
            self.assertEqual(len(rep_dry.l3_groups), 1)
            self.assertEqual(rep_dry.l4_protected, 5)  # cd1/cd2 + A/B/C
            self.assertTrue(dup_sub.exists())

            rep_apply = run_dedup(st, logger, dry_run=False, mode="delete", levels=("L1", "L2"))
            self.assertEqual(rep_apply.deleted_files, 1)
            self.assertEqual(rep_apply.moved_files, 1)
            self.assertEqual(rep_apply.removed_dirs, 1)
            self.assertTrue(dup_main.exists())
            self.assertFalse(dup_sub.exists())
            self.assertTrue((st.avs_root / "A/AVOP/AVOP-004/extra.jpg").exists())
            self.assertFalse((st.avs_root / "A/AVOP/AVOP-004_001").exists())
            # L3 與 L4 必須完好無缺
            self.assertTrue(l3_orig.exists())
            self.assertTrue(l3_c.exists())
            self.assertTrue((st.avs_root / "A/AVOP/AVOP-408/AVOP-408C.mp4").exists())

            # 驗證 mv.db 留存 deleted 與 move 事件
            conn = connect_db(st.db_path, read_only=True)
            try:
                del_row = conn.execute(
                    "SELECT status FROM media_files WHERE relative_path='A/AVOP/AVOP-004_001/1203144.mp4'"
                ).fetchone()
                self.assertEqual(del_row["status"], "deleted")
                del_loc = conn.execute(
                    "SELECT location_state FROM physical_locations WHERE relative_path='A/AVOP/AVOP-004_001/1203144.mp4'"
                ).fetchone()
                self.assertEqual(del_loc["location_state"], "deleted")
                tr_actions = {
                    r[0] for r in conn.execute("SELECT action FROM location_transitions")
                }
                self.assertIn("delete", tr_actions)
                self.assertIn("move", tr_actions)
            finally:
                conn.close()

    def test_migrate_covers_preserves_structure_and_db_lineage(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            st = _make_settings(root)
            ids = _init_temp_db(st)

            # 準備 SPA 圖片：既有 DB 封面 (A/ABP/ABP-003/1132875.jpg)、新大圖 (1132875L.jpg)、0/ 與 !/ 圖片
            f_old = st.avs_root / "A/ABP/ABP-003/1132875.jpg"
            f_big = st.avs_root / "A/ABP/ABP-003/1132875L.jpg"
            f_zero = st.avs_root / "0/200GANA/200GANA-100/cover.gif"
            f_bang = st.avs_root / "!/stray_pic.png"
            for p, content in [
                (f_old, b"\xff\xd8\xff" + b"A" * 6000),
                (f_big, b"\xff\xd8\xff" + b"B" * 6500),
                (f_zero, b"GIF89a" + b"C" * 300),
                (f_bang, b"\x89PNG\r\n\x1a\n" + b"D" * 300),
            ]:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(content)

            # 影片檔必須留在 SPA 不被動到
            f_vid = st.avs_root / "A/ABP/ABP-003/1132875.avi"
            f_vid.write_bytes(b"VIDDATA" * 100)

            with EvaWriter(st.db_path) as w:
                vid, _ = w.find_or_create_coded_video("ABP-003", metadata_source="test")
                w.add_code_alias(vid, "1132875", alias_type="arzon_id", source="test")
                w.upsert_media_file_and_location(
                    video_id=vid,
                    storage_root_id=ids["JCD_AVS"],
                    relative_path="A/ABP/ABP-003/1132875.jpg",
                    size_bytes=f_old.stat().st_size,
                    asset_type="cover",
                )
                w.upsert_media_file_and_location(
                    video_id=vid,
                    storage_root_id=ids["JCD_AVS"],
                    relative_path="A/ABP/ABP-003/1132875.avi",
                    size_bytes=f_vid.stat().st_size,
                    asset_type="video",
                )

            logger = EvaLogger(stream=io.StringIO())
            rep_dry = run_migrate_covers(st, logger, dry_run=True, alpha_only=False)
            self.assertEqual(rep_dry.total_found, 4)
            self.assertEqual(rep_dry.db_linked_existing, 1)
            self.assertEqual(rep_dry.db_new_linked, 1)
            self.assertEqual(rep_dry.moved_unlinked, 2)
            self.assertTrue(f_old.exists())

            rep = run_migrate_covers(st, logger, dry_run=False, alpha_only=False)
            self.assertEqual(rep.errors, 0)
            self.assertEqual(rep.moved_files, 4)
            self.assertFalse(f_old.exists())
            self.assertFalse(f_big.exists())
            self.assertFalse(f_zero.exists())
            self.assertFalse(f_bang.exists())
            self.assertTrue(f_vid.exists())
            self.assertTrue((st.cover_dir / "A/ABP/ABP-003/1132875.jpg").exists())
            self.assertTrue((st.cover_dir / "A/ABP/ABP-003/1132875L.jpg").exists())
            self.assertTrue((st.cover_dir / "0/200GANA/200GANA-100/cover.gif").exists())
            self.assertTrue((st.cover_dir / "!/stray_pic.png").exists())

            conn = connect_db(st.db_path, read_only=True)
            try:
                cov_id = int(conn.execute("SELECT root_id FROM storage_roots WHERE root_code='EVA_COVERS'").fetchone()[0])
                active_covers = conn.execute(
                    "SELECT relative_path, is_primary FROM media_files WHERE storage_root_id=? AND asset_type='cover' AND status='present' ORDER BY relative_path",
                    (cov_id,),
                ).fetchall()
                self.assertEqual(
                    [(r["relative_path"], r["is_primary"]) for r in active_covers],
                    [("A/ABP/ABP-003/1132875.jpg", 0), ("A/ABP/ABP-003/1132875L.jpg", 1)],
                )
                moved_out_cnt = conn.execute(
                    "SELECT COUNT(*) FROM physical_locations WHERE storage_root_id=? AND asset_type='cover' AND location_state='moved_out'",
                    (ids["JCD_AVS"],),
                ).fetchone()[0]
                self.assertEqual(moved_out_cnt, 2)
                self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
            finally:
                conn.close()

            # 驗證冪等重跑：若相同檔案再次出現在來源，直接去重移除
            f_old.write_bytes(b"\xff\xd8\xff" + b"A" * 6000)
            rep2 = run_migrate_covers(st, logger, dry_run=False, alpha_only=False)
            self.assertEqual(rep2.dedup_removed_src, 1)
            self.assertFalse(f_old.exists())

    def test_scan_extra_root_fc2_cross_pool_and_missing_reconcile(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fc2_dir = root / "FC2"
            fc2_dir.mkdir(parents=True, exist_ok=True)
            st = _make_settings(root)
            st.extra_roots = [
                ExtraRootConfig(
                    root_code="JCD_FC2",
                    display_name="JCD FC2 獨立集群",
                    nas_linux_path=fc2_dir,
                    smb_unc_path=r"\\spa\JCD\FC2",
                    macos_smb_path="smb://spa/JCD/FC2",
                    pool_group="nas_cachedev4",
                    code_prefix="FC2",
                    alpha_only=False,
                )
            ]
            ids = _init_temp_db(st)

            moved_bytes = b"fc2-video-moved" * 50
            with EvaWriter(st.db_path) as w:
                v1, _ = w.find_or_create_coded_video("FC2-PPV-941344", metadata_source="test")
                w.upsert_media_file_and_location(
                    video_id=v1,
                    storage_root_id=ids["CSD_VOL02"],
                    relative_path="FC2/[7sht.me]FC2PPV-941344/FC2PPV-941344.mp4",
                    size_bytes=len(moved_bytes),
                    asset_type="video",
                )
                v2, _ = w.find_or_create_coded_video("FC2-PPV-597145", metadata_source="test")
                w.upsert_media_file_and_location(
                    video_id=v2,
                    storage_root_id=ids["CSD_VOL02"],
                    relative_path="FC2/fc2-ppv-597145-1.mp4",
                    size_bytes=999,
                    asset_type="video",
                )

            # 實體新集群有搬過去的 FC2PPV-941344（去掉前綴）與新增 .txt，不含 FC2-PPV-597145
            new_vid = fc2_dir / "FC2PPV-941344" / "FC2PPV-941344.mp4"
            new_vid.parent.mkdir(parents=True, exist_ok=True)
            new_vid.write_bytes(moved_bytes)
            new_txt = fc2_dir / "FC2PPV-941344" / "FC2PPV-941344.txt"
            new_txt.write_text("info", encoding="utf-8")

            logger = EvaLogger(stream=io.StringIO())
            rep_dry = run_scan(st, logger, dry_run=True, root_code="JCD_FC2", reconcile_csd_prefix="FC2")
            self.assertEqual(rep_dry.disk_files, 2)
            self.assertEqual(rep_dry.moved_cross_pool, 1)
            self.assertEqual(rep_dry.added_files, 1)
            self.assertEqual(rep_dry.marked_missing, 1)
            self.assertEqual(rep_dry.errors, 0)

            rep_apply = run_scan(st, logger, dry_run=False, root_code="JCD_FC2", reconcile_csd_prefix="FC2")
            self.assertEqual(rep_apply.moved_cross_pool, 1)
            self.assertEqual(rep_apply.added_files, 1)
            self.assertEqual(rep_apply.marked_missing, 1)

            conn = connect_db(st.db_path, read_only=True)
            try:
                fc2_root_id = int(conn.execute("SELECT root_id FROM storage_roots WHERE root_code='JCD_FC2'").fetchone()[0])
                moved_row = conn.execute(
                    "SELECT storage_root_id, relative_path, status FROM media_files WHERE video_id=? AND asset_type='video'",
                    (v1,),
                ).fetchone()
                self.assertEqual(moved_row["storage_root_id"], fc2_root_id)
                self.assertEqual(moved_row["relative_path"], "FC2PPV-941344/FC2PPV-941344.mp4")
                self.assertEqual(moved_row["status"], "present")

                miss_row = conn.execute(
                    "SELECT status FROM media_files WHERE video_id=?", (v2,)
                ).fetchone()
                self.assertEqual(miss_row["status"], "missing")
                miss_loc = conn.execute(
                    "SELECT location_state FROM physical_locations WHERE video_id=? AND location_type='file'",
                    (v2,),
                ).fetchone()
                self.assertEqual(miss_loc["location_state"], "missing")
                # 確認舊 CSD moved_out 位置仍永久保留
                old_loc = conn.execute(
                    "SELECT location_state FROM physical_locations WHERE video_id=? AND storage_root_id=?",
                    (v1, ids["CSD_VOL02"]),
                ).fetchone()
                self.assertEqual(old_loc["location_state"], "moved_out")
            finally:
                conn.close()

            # 驗證冪等性
            rep_idemp = run_scan(st, logger, dry_run=True, root_code="JCD_FC2", reconcile_csd_prefix="FC2")
            self.assertEqual(rep_idemp.unchanged, 2)
            self.assertEqual(rep_idemp.moved_cross_pool, 0)
            self.assertEqual(rep_idemp.added_files, 0)
            self.assertEqual(rep_idemp.marked_missing, 0)


if __name__ == "__main__":
    unittest.main()
