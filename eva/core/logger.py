"""全域規範純文字日誌模組（stdout + 選配 --logfile 鏡像 + 版型 B 彙整）。

規範重點：
- 不輸出 JSON 到 console 或 log 檔。
- 單行格式：YYYY-MM-DD HH:MM:SS [LEVEL] 訊息
  標籤：[DEBUG]、[INFO]、[OK]、[SKIP]、[WARNING]、[ERROR]
- 彙整版型 B：
  第一行：YYYY-MM-DD HH:MM:SS [SUMMARY] 標題
  第二行起：縮排 2 格的明細
- --logfile 支援 {program} 與 {timestamp}，自動建立父目錄；
  失敗或無權限時印出 [ERROR] 並立即中止（非零退出碼）。
- --help 無論有無傳入 --logfile 都絕不建立目錄或寫檔。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
from typing import Iterable, TextIO

TZ_UTC8 = timezone(timedelta(hours=8))

LEVEL_ORDER = {
    "debug": 10,
    "info": 20,
    "ok": 20,
    "skip": 20,
    "warning": 30,
    "error": 40,
}


def now_ts_str() -> str:
    return datetime.now(TZ_UTC8).strftime("%Y-%m-%d %H:%M:%S")


def now_file_ts() -> str:
    return datetime.now(TZ_UTC8).strftime("%Y%m%d_%H%M%S")


class EvaLogger:
    """輸出至 stdout 並可選配鏡像寫入純文字 log 檔的日誌器，內建敏感資訊遮罩。"""

    def __init__(
        self,
        program: str = "eva",
        *,
        min_level: str = "info",
        logfile_pattern: str | None = None,
        stream: TextIO | None = None,
    ) -> None:
        self.program = program
        self.min_level_val = LEVEL_ORDER.get(min_level.lower(), 20)
        self._stream: TextIO = stream if stream is not None else sys.stdout
        self._file: TextIO | None = None
        self.logfile_path: Path | None = None
        self._secrets: list[str] = []

        if logfile_pattern:
            self.open_logfile(logfile_pattern)

    def set_level(self, level: str) -> None:
        self.min_level_val = LEVEL_ORDER.get(level.lower(), 20)

    def register_secret(self, secret: str | None) -> None:
        if not secret:
            return
        s = str(secret).strip()
        if len(s) >= 4 and s not in self._secrets:
            self._secrets.append(s)

    def redact(self, text: str) -> str:
        out = str(text)
        for sec in self._secrets:
            if sec in out:
                out = out.replace(sec, "<REDACTED>")
        return out

    def open_logfile(self, pattern: str) -> Path:
        """解析 {program}/{timestamp} 並建立父目錄與 log 檔，失敗時印 [ERROR] 並立即中止。"""
        expanded = pattern.replace("{program}", self.program).replace("{timestamp}", now_file_ts())
        path = Path(expanded).expanduser()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            fh = open(path, "a", encoding="utf-8")
        except OSError as exc:
            line = f"{now_ts_str()} [ERROR] 無法建立或寫入日誌檔 {path}：{self.redact(str(exc))}"
            self._stream.write(line + "\n")
            self._stream.flush()
            raise SystemExit(1) from None
        self._file = fh
        self.logfile_path = path
        return path

    def close(self) -> None:
        if self._file is not None:
            try:
                self._file.close()
            finally:
                self._file = None

    def _emit_raw(self, text: str) -> None:
        safe = self.redact(text)
        self._stream.write(safe + "\n")
        self._stream.flush()
        if self._file is not None:
            self._file.write(safe + "\n")
            self._file.flush()

    def _log(self, level_label: str, min_val: int, message: str) -> None:
        if min_val < self.min_level_val:
            return
        clean = str(message).replace("\r", " ").replace("\n", " ").strip()
        self._emit_raw(f"{now_ts_str()} [{level_label}] {clean}")

    def debug(self, message: str) -> None:
        self._log("DEBUG", 10, message)

    def info(self, message: str) -> None:
        self._log("INFO", 20, message)

    def ok(self, message: str) -> None:
        self._log("OK", 20, message)

    def skip(self, message: str) -> None:
        self._log("SKIP", 20, message)

    def warning(self, message: str) -> None:
        self._log("WARNING", 30, message)

    def error(self, message: str) -> None:
        self._log("ERROR", 40, message)

    def summary(self, title: str, details: Iterable[str]) -> None:
        """版型 B 彙整式輸出：第一行 [SUMMARY] 標題，第二行起縮排 2 格。"""
        clean_title = str(title).replace("\r", " ").replace("\n", " ").strip()
        self._emit_raw(f"{now_ts_str()} [SUMMARY] {clean_title}")
        for line in details:
            self._emit_raw(f"  {line}")
