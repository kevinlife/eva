"""核心模組測試：.env 動態載入、日誌遮罩與 --help 安全、_C / _LTX 與分段規則。"""

from __future__ import annotations

import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from eva.core.logger import EvaLogger
from eva.core.normalizer import (
    compact_alias_key,
    detect_chinese_sub,
    detect_ltx,
    detect_part_label,
    detect_uncensored,
    extract_code_from_filename,
    normalize_code,
    parse_filename_signals,
    score_video_quality,
)
from eva.core.settings import load_settings


class TestSettingsAndLogger(unittest.TestCase):
    def test_env_loading_and_dynamic_credentials(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            jp_env = root / "jp.env"
            jp_env.write_text(
                "JAV_PILOT_AUTH_USERNAME=alice\nJAV_PILOT_AUTH_PASSWORD=super_secret_pw\n",
                encoding="utf-8",
            )
            dl_env = root / "dl.env"
            dl_env.write_text(
                "ARIA2_RPC_SECRET=aria_tok_9999\nLITE115_SAVE_DIR_ID=12345\n",
                encoding="utf-8",
            )
            eva_env = root / "eva.env"
            eva_env.write_text(
                f"EVA_DB_PATH={root}/mv.db\n"
                f"EVA_AVS_ROOT={root}/AVS\n"
                f"JAV_PILOT_ENV_PATH={jp_env}\n"
                f"DL_ENV_PATH={dl_env}\n"
                "EVA_ENRICH_SOURCES=jav_pilot,javbus\n"
                f"EVA_EXTRA_ROOTS=JCD_FC2\n"
                f"EVA_ROOT_JCD_FC2_NAME=JCD FC2\n"
                f"EVA_ROOT_JCD_FC2_PATH={root}/FC2\n"
                "EVA_ROOT_JCD_FC2_SMB_UNC=\\\\nas\\FC2\n"
                "EVA_ROOT_JCD_FC2_PREFIX=FC2\n",
                encoding="utf-8",
            )
            st = load_settings(eva_env)
            self.assertEqual(len(st.extra_roots), 1)
            self.assertEqual(st.extra_roots[0].root_code, "JCD_FC2")
            self.assertEqual(st.extra_roots[0].code_prefix, "FC2")
            self.assertEqual(st.extra_roots[0].smb_unc_path, r"\\nas\FC2")
            self.assertEqual(st.jav_pilot_username, "alice")
            self.assertEqual(st.jav_pilot_password, "super_secret_pw")
            self.assertEqual(st.aria2_rpc_secret, "aria_tok_9999")
            self.assertEqual(st.lite115_save_dir_id, "12345")
            self.assertEqual(st.enrich_sources, ["jav_pilot", "javbus"])

            buf = io.StringIO()
            log_pattern = str(root / "logs" / "{program}_{timestamp}.log")
            logger = EvaLogger(program="eva_test", logfile_pattern=log_pattern, stream=buf)
            st.register_secrets(logger)
            logger.info("pwd=super_secret_pw token=aria_tok_9999")
            logger.summary("彙整", ["明細一", "明細二"])
            logger.close()

            out = buf.getvalue()
            self.assertNotIn("super_secret_pw", out)
            self.assertNotIn("aria_tok_9999", out)
            self.assertIn("<REDACTED>", out)
            self.assertIn("[SUMMARY] 彙整", out)
            self.assertIn("\n  明細一\n  明細二\n", out)

            assert logger.logfile_path is not None and logger.logfile_path.exists()
            file_content = logger.logfile_path.read_text(encoding="utf-8")
            self.assertEqual(out, file_content)

    def test_help_never_creates_logfile_dir(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            non_exist_dir = Path(td) / "must_not_exist"
            log_path = non_exist_dir / "{program}_{timestamp}.log"
            for argv in (
                ["--help", "--logfile", str(log_path)],
                ["stats", "--help", "--logfile", str(log_path)],
            ):
                proc = subprocess.run(
                    [sys.executable, "-m", "eva.cli", *argv],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc.returncode, 0)
                self.assertFalse(non_exist_dir.exists())

    def test_global_options_accepted_before_and_after_subcommand(self) -> None:
        from eva.cli import _build_parser

        parser = _build_parser()
        a1 = parser.parse_args(["--env-file", "/tmp/a.env", "--logfile", "/tmp/a.log", "--log-level", "debug", "stats"])
        self.assertEqual(str(a1.env_file), "/tmp/a.env")
        self.assertEqual(a1.logfile, "/tmp/a.log")
        self.assertEqual(a1.log_level, "debug")

        a2 = parser.parse_args(["stats", "--env-file", "/tmp/b.env", "--logfile", "/tmp/b.log", "--log-level", "warning"])
        self.assertEqual(str(a2.env_file), "/tmp/b.env")
        self.assertEqual(a2.logfile, "/tmp/b.log")
        self.assertEqual(a2.log_level, "warning")

    def test_to_sqlite_i64_handles_unsigned_cifs_inode(self) -> None:
        from eva.core.db import to_sqlite_i64

        self.assertIsNone(to_sqlite_i64(None))
        self.assertEqual(to_sqlite_i64(42), 42)
        huge = 15350493437376784456
        conv = to_sqlite_i64(huge)
        assert conv is not None
        self.assertLessEqual(conv, (1 << 63) - 1)
        self.assertGreaterEqual(conv, -(1 << 63))
        self.assertEqual(conv & 0xFFFFFFFFFFFFFFFF, huge)
        self.assertNotEqual(to_sqlite_i64(huge), to_sqlite_i64(huge + 1))


class TestNormalizerDomainRules(unittest.TestCase):
    def test_code_normalization_and_alias(self) -> None:
        self.assertEqual(normalize_code("dph-50"), "DPH-050")
        self.assertEqual(normalize_code("R-STAR-387"), "STAR-387")
        self.assertEqual(normalize_code("9MIDE-481"), "MIDE-481")
        self.assertEqual(normalize_code("S-CUTE-353"), "S-CUTE-353")
        self.assertEqual(compact_alias_key("ABP-041"), "ABP41")
        self.assertEqual(extract_code_from_filename("hhd800.com@ABF-129.mp4"), "ABF-129")
        self.assertEqual(extract_code_from_filename("1024fj.com_ABP-606_UNCENSORED_LEAKED.mp4"), "ABP-606")
        # FC2 獨立集群變體正規化
        self.assertEqual(extract_code_from_filename("FC2PPV-1505872.mp4"), "FC2-PPV-1505872")
        self.assertEqual(extract_code_from_filename("Fc2 PPV 2627836.mp4"), "FC2-PPV-2627836")
        self.assertEqual(extract_code_from_filename("FC2-PPV 778927.txt"), "FC2-PPV-778927")
        self.assertEqual(extract_code_from_filename("fc2ppv-807966-C.mp4"), "FC2-PPV-807966")
        self.assertEqual(normalize_code("FC2PPV-941344"), "FC2-PPV-941344")

    def test_ch_sub_and_ltx_priority_rules(self) -> None:
        # _C 代表中文字幕（不應誤判為 part C）
        sig_c = parse_filename_signals("ABP-408_C.mp4")
        self.assertEqual(sig_c.is_ch_sub, 1)
        self.assertIsNone(sig_c.part_label)
        self.assertTrue(detect_chinese_sub("1148022_C.mp4"))
        self.assertTrue(detect_chinese_sub("sone-565ch.mp4"))

        # _LTX 代表清晰的無碼（流出），分數高於一般無碼
        sig_ltx = parse_filename_signals("SNOS-535_LTX.mp4")
        sig_unc = parse_filename_signals("SNOS-535_UNCENSORED.mp4")
        self.assertEqual(sig_ltx.is_ltx, 1)
        self.assertEqual(sig_ltx.is_uncensored, 1)
        self.assertTrue(detect_ltx("SNOS-535_LTX.mp4"))
        self.assertTrue(detect_uncensored("SNOS-535_LTX.mp4", is_ltx=True))

        score_ltx = score_video_quality("SNOS-535_LTX.mp4", 4_000_000_000, sig_ltx)
        score_unc = score_video_quality("SNOS-535_UNCENSORED.mp4", 8_000_000_000, sig_unc)
        self.assertGreater(score_ltx, score_unc)

    def test_multipart_detection(self) -> None:
        self.assertEqual(detect_part_label("[ThZu.Cc]avop-405cd1"), "CD1")
        self.assertEqual(detect_part_label("140794A"), "A")
        self.assertEqual(detect_part_label("140794B"), "B")
        self.assertEqual(detect_part_label("AVOP-404-A"), "A")
        self.assertIsNone(detect_part_label("ABP-408-C"))


if __name__ == "__main__":
    unittest.main()
