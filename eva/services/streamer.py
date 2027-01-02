"""「小姐姐狂想曲」線上播放（串流）、FFmpeg / Intel VAAPI 轉碼與編碼快取服務。

設計重點（遵循專案 AGENTS.md 與全域日誌規則）：
- 僅供非唯讀模式使用（呼叫端與 API 層均強制檢查 readonly）。
- 四級智慧分流：
  1. direct            : 原生 HTTP 206 Range 直出（.mp4/.m4v/.webm 且瀏覽器原生編碼）。
  2. remux_hls         : FFmpeg 無損換封裝 HLS（.mkv/.ts 等內含 H.264/HEVC，-c:v copy）。
  3. transcode_gpu_hls : Intel VAAPI 硬編 H.264 HLS（.avi/.wmv/.rmvb 等，CPU 軟解 + h264_vaapi 硬編）。
  4. transcode_cpu_hls : 無 VAAPI 或 GPU 初始化失敗時自動降級 libx264 軟編備援。
  5. unsupported       : 光碟映像（.iso）、檔案缺失、儲存池離線或無法解碼。
- 編碼探測資訊快取於 mv.db 的 media_streams 表，比對 size_bytes + mtime_ns 自動失效。
- 錯誤與不支援紀錄一律以純文字單行格式寫入 logs/eva_stream_YYYYMMDD.log（不含 JSON 與機密）。
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import threading
import time
from typing import Any, Callable
import uuid

from eva.core.db import connect_db, ensure_media_streams_table
from eva.core.eva_writer import now_utc8_str
from eva.core.path_resolver import (
    derive_container_mount_prefix,
    normalize_relpath,
    resolve_runtime_root_path,
)
from eva.core.settings import EvaSettings

_TZ_UTC8 = timezone(timedelta(hours=8))

_UNSUPPORTED_EXTS = {".iso", ".img", ".bin", ".nrg", ".mdf", ".mds", ".rar", ".zip", ".7z"}
_DIRECT_MP4_EXTS = {".mp4", ".m4v"}
_DIRECT_WEBM_EXTS = {".webm"}
_DIRECT_MP4_VIDEO_CODECS = {"h264", "hevc", "av1", "vp9"}
_DIRECT_MP4_AUDIO_CODECS = {"", "aac", "mp3", "opus", "flac"}
_DIRECT_WEBM_VIDEO_CODECS = {"vp8", "vp9", "av1"}
_DIRECT_WEBM_AUDIO_CODECS = {"", "opus", "vorbis"}
_H264_8BIT_PIX_FMTS = {"", "yuv420p", "yuvj420p"}

_HLS_SEGMENT_RE = re.compile(r"^seg_\d{5}\.(ts|m4s)$")
_SESSION_ID_RE = re.compile(r"^str_[a-f0-9]{12}$")

_SESSION_IDLE_TIMEOUT_SEC = 35.0
_REAPER_INTERVAL_SEC = 10.0
_PLAYLIST_READY_TIMEOUT_SEC = 12.0

STRATEGY_LABELS: dict[str, str] = {
    "direct": "原畫直出",
    "remux_hls": "無損封裝",
    "transcode_gpu_hls": "GPU 轉碼",
    "transcode_cpu_hls": "CPU 轉碼",
    "unsupported": "不支援串流",
}

QUALITY_PRESETS: dict[str, dict[str, Any]] = {
    "original": {
        "label": "原畫",
        "max_height": None,
        "video_bitrate": None,
        "video_maxrate": None,
        "video_bufsize": None,
        "audio_bitrate": None,
    },
    "720p": {
        "label": "720p",
        "max_height": 720,
        "video_bitrate": "2000k",
        "video_maxrate": "2600k",
        "video_bufsize": "4000k",
        "audio_bitrate": "128k",
    },
    "480p": {
        "label": "480p",
        "max_height": 480,
        "video_bitrate": "900k",
        "video_maxrate": "1200k",
        "video_bufsize": "1800k",
        "audio_bitrate": "96k",
    },
}


def normalize_quality(raw: str | None) -> str:
    """驗證並正規化串流畫質檔位（僅接受 original / 720p / 480p）。"""
    clean = str(raw or "").strip().lower()
    if not clean:
        return "original"
    if clean not in QUALITY_PRESETS:
        raise ValueError(f"不支援的畫質選項：{raw}")
    return clean


def normalize_start_sec(raw: Any, duration_sec: float | None = None) -> float:
    """驗證並夾值續播起始秒數（非數字拋出 ValueError）。"""
    if raw is None or str(raw).strip() == "":
        return 0.0
    try:
        val = float(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("start_sec 必須為數字") from exc
    if not math.isfinite(val):
        raise ValueError("start_sec 必須為數字")
    if val < 0.0:
        val = 0.0
    if duration_sec is not None:
        try:
            dur = float(duration_sec)
            if math.isfinite(dur) and dur > 5.0:
                val = min(val, max(0.0, dur - 2.0))
        except (TypeError, ValueError):
            pass
    return round(val, 2)

_log_lock = threading.Lock()
_vaapi_lock = threading.Lock()
_vaapi_cached: bool | None = None


def write_stream_log(settings: EvaSettings, level: str, message: str) -> str:
    """以全域純文字格式寫入 logs/eva_stream_YYYYMMDD.log，回傳檔名（不含目錄絕對路徑）。"""
    now = datetime.now(_TZ_UTC8)
    filename = f"eva_stream_{now.strftime('%Y%m%d')}.log"
    ts_str = now.strftime("%Y-%m-%d %H:%M:%S")
    clean_msg = " ".join(str(message or "").replace("\r", " ").replace("\n", " | ").split())
    line = f"{ts_str} [{level.upper()}] {clean_msg}\n"
    try:
        log_dir = Path(settings.stream_log_dir)
        log_dir.mkdir(parents=True, exist_ok=True)
        with _log_lock:
            with (log_dir / filename).open("a", encoding="utf-8") as fh:
                fh.write(line)
    except OSError:
        pass
    return filename


def _parse_fps(raw: str | None) -> float | None:
    if not raw:
        return None
    s = str(raw).strip()
    if "/" in s:
        num_s, den_s = s.split("/", 1)
        try:
            num = float(num_s)
            den = float(den_s)
            if den > 0 and num >= 0:
                return round(num / den, 3)
        except ValueError:
            return None
    try:
        val = float(s)
        return round(val, 3) if val >= 0 else None
    except ValueError:
        return None


def _guess_direct_mime(ext: str) -> str:
    e = (ext or "").lower()
    if e == ".webm":
        return "video/webm"
    if e in (".mp4", ".m4v"):
        return "video/mp4"
    return "application/octet-stream"


def _row_to_stream_info(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    d = dict(row)
    return {
        "file_id": int(d["file_id"]),
        "size_bytes": d.get("size_bytes"),
        "mtime_ns": d.get("mtime_ns"),
        "container_format": d.get("container_format"),
        "duration_sec": float(d["duration_sec"]) if d.get("duration_sec") is not None else None,
        "bitrate_kbps": int(d["bitrate_kbps"]) if d.get("bitrate_kbps") is not None else None,
        "width": int(d["width"]) if d.get("width") is not None else None,
        "height": int(d["height"]) if d.get("height") is not None else None,
        "video_codec": d.get("video_codec"),
        "video_profile": d.get("video_profile"),
        "pix_fmt": d.get("pix_fmt"),
        "fps": float(d["fps"]) if d.get("fps") is not None else None,
        "audio_codec": d.get("audio_codec"),
        "audio_channels": int(d["audio_channels"]) if d.get("audio_channels") is not None else None,
        "audio_sample_rate": int(d["audio_sample_rate"]) if d.get("audio_sample_rate") is not None else None,
        "play_strategy": d.get("play_strategy"),
        "probe_status": d.get("probe_status") or "ok",
        "probe_error": d.get("probe_error"),
        "probed_at": d.get("probed_at"),
    }


def detect_vaapi_available(*, force_refresh: bool = False) -> bool:
    """檢測目前環境是否可成功使用 Intel VAAPI 硬體編碼（結果會快取避免重複探測）。"""
    global _vaapi_cached
    with _vaapi_lock:
        if _vaapi_cached is not None and not force_refresh:
            return _vaapi_cached
        dri = Path("/dev/dri/renderD128")
        if not dri.exists() or shutil.which("ffmpeg") is None:
            _vaapi_cached = False
            return False
        try:
            proc = subprocess.run(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-init_hw_device",
                    f"vaapi=va:{dri}",
                    "-filter_hw_device",
                    "va",
                    "-f",
                    "lavfi",
                    "-i",
                    "testsrc=size=320x180:rate=15:duration=0.2",
                    "-vf",
                    "format=nv12,hwupload",
                    "-c:v",
                    "h264_vaapi",
                    "-f",
                    "null",
                    "-",
                ],
                capture_output=True,
                text=True,
                timeout=8,
            )
            _vaapi_cached = proc.returncode == 0
        except Exception:
            _vaapi_cached = False
        return bool(_vaapi_cached)


def decide_play_strategy(
    ext: str,
    info: dict[str, Any],
    *,
    hwaccel_mode: str = "auto",
    vaapi_ready: bool = False,
) -> str:
    """依容器副檔名、編碼與硬體加速狀態決定四級串流策略。"""
    low_ext = (ext or "").strip().lower()
    if low_ext in _UNSUPPORTED_EXTS:
        return "unsupported"

    vcodec = str(info.get("video_codec") or "").strip().lower()
    if not vcodec:
        return "unsupported"
    pix_fmt = str(info.get("pix_fmt") or "").strip().lower()
    acodec = str(info.get("audio_codec") or "").strip().lower()

    # Tier 1: 原生 HTTP 206 Range 直出
    if low_ext in _DIRECT_MP4_EXTS:
        v_ok = vcodec in _DIRECT_MP4_VIDEO_CODECS and (
            vcodec != "h264" or pix_fmt in _H264_8BIT_PIX_FMTS
        )
        a_ok = acodec in _DIRECT_MP4_AUDIO_CODECS
        if v_ok and a_ok:
            return "direct"
    elif low_ext in _DIRECT_WEBM_EXTS:
        if vcodec in _DIRECT_WEBM_VIDEO_CODECS and acodec in _DIRECT_WEBM_AUDIO_CODECS:
            return "direct"

    # Tier 2: 無損換封裝成 HLS（-c:v copy，零重編碼）
    if vcodec in ("h264", "hevc") and (vcodec != "h264" or pix_fmt in _H264_8BIT_PIX_FMTS):
        return "remux_hls"

    # Tier 3: 即時轉碼成 H.264/AAC HLS（GPU VAAPI 優先，否則 CPU libx264）
    mode = (hwaccel_mode or "auto").strip().lower()
    if mode != "cpu" and vaapi_ready:
        return "transcode_gpu_hls"
    return "transcode_cpu_hls"


def _run_ffprobe_json(file_path: Path) -> dict[str, Any]:
    if shutil.which("ffprobe") is None:
        raise RuntimeError("系統未安裝 ffprobe，無法偵測影片編碼資訊")
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(file_path),
        ],
        capture_output=True,
        text=True,
        timeout=20,
    )
    if proc.returncode != 0:
        err = (proc.stderr or "").strip() or f"ffprobe exit code {proc.returncode}"
        raise RuntimeError(err[:500])
    try:
        return json.loads(proc.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"ffprobe 輸出解析失敗：{exc}") from exc


def parse_ffprobe_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """將 ffprobe JSON 解析為 media_streams 欄位字典。"""
    fmt = payload.get("format") or {}
    streams = payload.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)

    duration_sec: float | None = None
    if fmt.get("duration") not in (None, "", "N/A"):
        try:
            duration_sec = round(float(fmt["duration"]), 2)
        except (TypeError, ValueError):
            duration_sec = None

    bitrate_kbps: int | None = None
    if fmt.get("bit_rate") not in (None, "", "N/A"):
        try:
            bitrate_kbps = max(0, int(int(fmt["bit_rate"]) // 1000))
        except (TypeError, ValueError):
            bitrate_kbps = None

    fps = None
    if v is not None:
        fps = _parse_fps(v.get("avg_frame_rate")) or _parse_fps(v.get("r_frame_rate"))

    return {
        "container_format": str(fmt.get("format_name") or "").strip() or None,
        "duration_sec": duration_sec,
        "bitrate_kbps": bitrate_kbps,
        "width": int(v["width"]) if (v and v.get("width") is not None) else None,
        "height": int(v["height"]) if (v and v.get("height") is not None) else None,
        "video_codec": str(v.get("codec_name") or "").strip().lower() or None if v else None,
        "video_profile": str(v.get("profile") or "").strip() or None if v else None,
        "pix_fmt": str(v.get("pix_fmt") or "").strip().lower() or None if v else None,
        "fps": fps,
        "audio_codec": str(a.get("codec_name") or "").strip().lower() or None if a else None,
        "audio_channels": int(a["channels"]) if (a and a.get("channels") is not None) else None,
        "audio_sample_rate": (
            int(a["sample_rate"]) if (a and a.get("sample_rate") not in (None, "", "N/A")) else None
        ),
    }


def _resolve_media_file_row(
    conn: sqlite3.Connection,
    settings: EvaSettings,
    file_id: int,
) -> dict[str, Any]:
    """查詢並安全對應現役影片檔的執行期實體路徑（含路徑穿越防護）。"""
    row = conn.execute(
        """
        SELECT m.file_id, m.video_id, m.asset_type, m.status, m.storage_root_id,
               m.relative_path, m.filename, m.ext, m.size_bytes, m.mtime_ns,
               sr.root_code, sr.nas_linux_path,
               v.canonical_code
        FROM media_files m
        JOIN storage_roots sr ON sr.root_id = m.storage_root_id
        JOIN videos v ON v.video_id = m.video_id
        WHERE m.file_id = ?
        """,
        (int(file_id),),
    ).fetchone()
    if not row:
        raise LookupError("找不到指定的影片檔案紀錄")
    if str(row["asset_type"]) != "video":
        raise ValueError("僅支援播放影片類型檔案")
    if str(row["status"]) != "present":
        raise FileNotFoundError("此影片檔案目前非現役在庫狀態")

    jcd_row = conn.execute(
        "SELECT nas_linux_path FROM storage_roots WHERE UPPER(root_code) = 'JCD_AVS'"
    ).fetchone()
    mount_prefix_map = derive_container_mount_prefix(
        str(jcd_row["nas_linux_path"]) if jcd_row and jcd_row["nas_linux_path"] else None,
        settings.avs_root,
    )
    root_runtime = resolve_runtime_root_path(
        str(row["root_code"]),
        str(row["nas_linux_path"]),
        avs_root=settings.avs_root,
        cover_dir=settings.cover_dir,
        extra_roots=settings.extra_roots,
        mount_prefix_map=mount_prefix_map,
    )
    rel = normalize_relpath(str(row["relative_path"]))
    full_path = (root_runtime / rel).resolve()
    try:
        full_path.relative_to(root_runtime.resolve())
    except Exception as exc:
        raise PermissionError("禁止存取儲存池以外的路徑") from exc

    d = dict(row)
    d["abs_path"] = full_path
    d["ext"] = (str(d.get("ext") or "") or full_path.suffix).lower()
    return d


def _build_ffmpeg_command(
    input_path: Path,
    work_dir: Path,
    strategy: str,
    stream_info: dict[str, Any],
    *,
    quality: str = "original",
    start_sec: float = 0.0,
) -> list[str]:
    clean_quality = normalize_quality(quality)
    clean_start = normalize_start_sec(start_sec)
    vcodec = str(stream_info.get("video_codec") or "").lower()
    acodec = str(stream_info.get("audio_codec") or "").lower()
    playlist = str(work_dir / "index.m3u8")
    seg_pattern = str(work_dir / "seg_%05d.ts")

    cmd: list[str] = ["ffmpeg", "-hide_banner", "-loglevel", "warning", "-nostdin", "-y"]

    if strategy == "transcode_gpu_hls":
        cmd.extend(["-init_hw_device", "vaapi=va:/dev/dri/renderD128", "-filter_hw_device", "va"])

    # 快速輸入端定位（必須置於 -i 之前）
    if clean_start >= 1.0:
        cmd.extend(["-ss", f"{clean_start:.2f}"])

    cmd.extend(["-i", str(input_path)])

    # 僅選取第一組視訊與可選音訊軌，略過內嵌字幕／附件以免封裝失敗
    cmd.extend(["-map", "0:v:0", "-map", "0:a:0?"])

    if clean_quality in ("720p", "480p"):
        preset = QUALITY_PRESETS[clean_quality]
        max_h = int(preset["max_height"])
        src_h = stream_info.get("height")
        need_scale = (src_h is None) or (int(src_h) > max_h)

        if strategy == "transcode_gpu_hls":
            vf = f"format=nv12,hwupload,scale_vaapi=w=-2:h={max_h}" if need_scale else "format=nv12,hwupload"
            cmd.extend(
                [
                    "-vf",
                    vf,
                    "-c:v",
                    "h264_vaapi",
                    "-rc_mode",
                    "VBR",
                    "-b:v",
                    str(preset["video_bitrate"]),
                    "-maxrate",
                    str(preset["video_maxrate"]),
                    "-bufsize",
                    str(preset["video_bufsize"]),
                    "-g",
                    "60",
                    "-keyint_min",
                    "60",
                ]
            )
            if acodec:
                cmd.extend(["-c:a", "aac", "-b:a", str(preset["audio_bitrate"]), "-ac", "2"])
        elif strategy == "transcode_cpu_hls":
            if need_scale:
                cmd.extend(["-vf", f"scale=-2:{max_h}"])
            cmd.extend(
                [
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "24",
                    "-maxrate",
                    str(preset["video_maxrate"]),
                    "-bufsize",
                    str(preset["video_bufsize"]),
                    "-pix_fmt",
                    "yuv420p",
                    "-g",
                    "60",
                    "-keyint_min",
                    "60",
                    "-sc_threshold",
                    "0",
                ]
            )
            if acodec:
                cmd.extend(["-c:a", "aac", "-b:a", str(preset["audio_bitrate"]), "-ac", "2"])
        else:
            raise ValueError(f"不支援的 HLS 策略：{strategy}")
    elif strategy == "remux_hls":
        cmd.extend(["-c:v", "copy"])
        if vcodec == "h264":
            cmd.extend(["-bsf:v", "h264_mp4toannexb"])
        elif vcodec == "hevc":
            cmd.extend(["-bsf:v", "hevc_mp4toannexb"])
        if acodec == "aac":
            cmd.extend(["-c:a", "copy"])
        elif acodec:
            cmd.extend(["-c:a", "aac", "-b:a", "192k", "-ac", "2"])
    elif strategy == "transcode_gpu_hls":
        # 混合管線：CPU 軟解相容所有老舊編碼（Xvid/WMV3/RMVB），VAAPI 硬編輸出 H.264 4Mbps 級別
        cmd.extend(
            [
                "-vf",
                "format=nv12,hwupload",
                "-c:v",
                "h264_vaapi",
                "-qp",
                "23",
                "-g",
                "60",
                "-keyint_min",
                "60",
            ]
        )
        if acodec:
            cmd.extend(["-c:a", "aac", "-b:a", "160k", "-ac", "2"])
    elif strategy == "transcode_cpu_hls":
        cmd.extend(
            [
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "23",
                "-pix_fmt",
                "yuv420p",
                "-g",
                "60",
                "-keyint_min",
                "60",
                "-sc_threshold",
                "0",
            ]
        )
        if acodec:
            cmd.extend(["-c:a", "aac", "-b:a", "160k", "-ac", "2"])
    else:
        raise ValueError(f"不支援的 HLS 策略：{strategy}")

    cmd.extend(
        [
            "-f",
            "hls",
            "-hls_time",
            "4",
            "-hls_list_size",
            "0",
            "-hls_playlist_type",
            "event",
            "-hls_flags",
            "independent_segments+append_list",
            "-hls_segment_filename",
            seg_pattern,
            playlist,
        ]
    )
    return cmd


@dataclass
class _HlsSession:
    session_id: str
    file_id: int
    video_id: int
    filename: str
    strategy: str
    work_dir: Path
    proc: subprocess.Popen[str]
    stderr_tail: deque[str]
    created_at: float
    last_access: float


class StreamManager:
    """執行緒安全的串流編碼快取與 HLS FFmpeg 會話管理器。"""

    def __init__(self, settings: EvaSettings, *, readonly: bool = False) -> None:
        self.settings = settings
        self.readonly = bool(readonly)
        self._lock = threading.Lock()
        self._sessions: dict[str, _HlsSession] = {}
        self._stop_event = threading.Event()
        self._reaper_started = False

        if not self.readonly:
            self._cleanup_stale_tmp_dirs()

    def _cleanup_stale_tmp_dirs(self) -> None:
        root = Path(self.settings.hls_tmp_dir)
        if not root.is_dir():
            return
        for child in root.iterdir():
            if child.is_dir() and child.name.startswith("str_"):
                shutil.rmtree(child, ignore_errors=True)

    def _ensure_reaper(self) -> None:
        with self._lock:
            if self._reaper_started or self._stop_event.is_set():
                return
            self._reaper_started = True
        th = threading.Thread(target=self._reaper_loop, name="eva-stream-reaper", daemon=True)
        th.start()

    def _reaper_loop(self) -> None:
        while not self._stop_event.wait(_REAPER_INTERVAL_SEC):
            now = time.monotonic()
            expired: list[str] = []
            with self._lock:
                for sid, sess in self._sessions.items():
                    if now - sess.last_access > _SESSION_IDLE_TIMEOUT_SEC:
                        expired.append(sid)
            for sid in expired:
                self._terminate_session(sid, reason="idle_timeout")

    def _terminate_session(self, session_id: str, *, reason: str = "closed") -> bool:
        with self._lock:
            sess = self._sessions.pop(session_id, None)
        if sess is None:
            return False
        proc = sess.proc
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                    proc.wait(timeout=2)
                except Exception:
                    pass
        shutil.rmtree(sess.work_dir, ignore_errors=True)
        if reason != "closed":
            write_stream_log(
                self.settings,
                "INFO",
                f"已回收串流會話 {session_id}（file_id={sess.file_id}, strategy={sess.strategy}, reason={reason}）",
            )
        return True

    def shutdown_all(self) -> None:
        self._stop_event.set()
        with self._lock:
            sids = list(self._sessions.keys())
        for sid in sids:
            self._terminate_session(sid, reason="server_shutdown")

    def _evict_if_full(self) -> None:
        max_n = max(1, int(self.settings.max_transcode_sessions))
        with self._lock:
            # 僅針對轉碼／remux 會話計數（先回收已退出的）
            dead = [sid for sid, s in self._sessions.items() if s.proc.poll() is not None]
            active_trans = [
                (s.last_access, sid)
                for sid, s in self._sessions.items()
                if s.proc.poll() is None and s.strategy in ("transcode_gpu_hls", "transcode_cpu_hls")
            ]
        for sid in dead:
            self._terminate_session(sid, reason="exited")
        if len(active_trans) >= max_n:
            active_trans.sort(key=lambda pair: pair[0])
            evict_sid = active_trans[0][1]
            self._terminate_session(evict_sid, reason="evicted_for_capacity")

    def _upsert_stream_cache(self, conn: sqlite3.Connection, rec: dict[str, Any]) -> None:
        ensure_media_streams_table(conn)
        conn.execute(
            """
            INSERT INTO media_streams (
                file_id, size_bytes, mtime_ns, container_format, duration_sec, bitrate_kbps,
                width, height, video_codec, video_profile, pix_fmt, fps,
                audio_codec, audio_channels, audio_sample_rate,
                play_strategy, probe_status, probe_error, probed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(file_id) DO UPDATE SET
                size_bytes = excluded.size_bytes,
                mtime_ns = excluded.mtime_ns,
                container_format = excluded.container_format,
                duration_sec = excluded.duration_sec,
                bitrate_kbps = excluded.bitrate_kbps,
                width = excluded.width,
                height = excluded.height,
                video_codec = excluded.video_codec,
                video_profile = excluded.video_profile,
                pix_fmt = excluded.pix_fmt,
                fps = excluded.fps,
                audio_codec = excluded.audio_codec,
                audio_channels = excluded.audio_channels,
                audio_sample_rate = excluded.audio_sample_rate,
                play_strategy = excluded.play_strategy,
                probe_status = excluded.probe_status,
                probe_error = excluded.probe_error,
                probed_at = excluded.probed_at
            """,
            (
                int(rec["file_id"]),
                rec.get("size_bytes"),
                rec.get("mtime_ns"),
                rec.get("container_format"),
                rec.get("duration_sec"),
                rec.get("bitrate_kbps"),
                rec.get("width"),
                rec.get("height"),
                rec.get("video_codec"),
                rec.get("video_profile"),
                rec.get("pix_fmt"),
                rec.get("fps"),
                rec.get("audio_codec"),
                rec.get("audio_channels"),
                rec.get("audio_sample_rate"),
                rec.get("play_strategy"),
                rec.get("probe_status") or "ok",
                rec.get("probe_error"),
                rec.get("probed_at") or now_utc8_str(),
            ),
        )
        conn.commit()

    def probe_and_cache(
        self,
        file_id: int,
        *,
        force_reprobe: bool = False,
        probe_runner: Callable[[Path], dict[str, Any]] | None = None,
        vaapi_ready: bool | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any], bool]:
        """探測並快取編碼資訊，回傳 (media_row, stream_info, cache_hit)。"""
        if self.readonly:
            raise PermissionError("目前為唯讀查詢模式，已停用線上播放功能")

        conn = connect_db(self.settings.db_path, busy_timeout_ms=self.settings.busy_timeout_ms, read_only=False)
        try:
            ensure_media_streams_table(conn)
            meta = _resolve_media_file_row(conn, self.settings, file_id)
            abs_path: Path = meta["abs_path"]
            if not abs_path.is_file():
                log_file = write_stream_log(
                    self.settings,
                    "WARNING",
                    f"檔案不存在或儲存池未掛載 file_id={file_id} file={meta['filename']} root={meta['root_code']}",
                )
                err_info = {
                    "file_id": int(file_id),
                    "play_strategy": "unsupported",
                    "probe_status": "missing",
                    "probe_error": f"儲存池 {meta['root_code']} 未掛載或影片檔案不存在",
                    "probed_at": now_utc8_str(),
                    "_log_file": log_file,
                }
                return meta, err_info, False

            st = abs_path.stat()
            cur_size = int(st.st_size)
            cur_mtime = int(st.st_mtime_ns)

            if not force_reprobe:
                cached_row = conn.execute(
                    "SELECT * FROM media_streams WHERE file_id = ?",
                    (int(file_id),),
                ).fetchone()
                if cached_row is not None:
                    cached = _row_to_stream_info(cached_row)
                    if (
                        cached.get("size_bytes") == cur_size
                        and cached.get("mtime_ns") == cur_mtime
                    ):
                        # 若先前為 OK，依目前 hwaccel 設定動態更新可選策略（例如主機 GPU 狀態改變）
                        if cached.get("probe_status") == "ok":
                            hw_ok = (
                                vaapi_ready
                                if vaapi_ready is not None
                                else (
                                    detect_vaapi_available()
                                    if self.settings.ffmpeg_hwaccel != "cpu"
                                    else False
                                )
                            )
                            cached["play_strategy"] = decide_play_strategy(
                                meta["ext"],
                                cached,
                                hwaccel_mode=self.settings.ffmpeg_hwaccel,
                                vaapi_ready=hw_ok,
                            )
                        return meta, cached, True

            # 光碟映像等直接判定不支援，不必啟動 ffprobe
            if meta["ext"] in _UNSUPPORTED_EXTS:
                reason = f"不支援的光碟映像或封存格式（{meta['ext']}）"
                log_file = write_stream_log(
                    self.settings,
                    "INFO",
                    f"判定不支援串流 file_id={file_id} file={meta['filename']} ext={meta['ext']} reason={reason}",
                )
                rec = {
                    "file_id": int(file_id),
                    "size_bytes": cur_size,
                    "mtime_ns": cur_mtime,
                    "play_strategy": "unsupported",
                    "probe_status": "unsupported",
                    "probe_error": reason,
                    "probed_at": now_utc8_str(),
                }
                self._upsert_stream_cache(conn, rec)
                rec["_log_file"] = log_file
                return meta, rec, False

            runner = probe_runner or _run_ffprobe_json
            try:
                raw_payload = runner(abs_path)
                parsed = parse_ffprobe_payload(raw_payload)
            except Exception as exc:
                err_msg = f"編碼探測失敗：{exc}"
                log_file = write_stream_log(
                    self.settings,
                    "ERROR",
                    f"ffprobe 失敗 file_id={file_id} file={meta['filename']} ext={meta['ext']} err={exc}",
                )
                rec = {
                    "file_id": int(file_id),
                    "size_bytes": cur_size,
                    "mtime_ns": cur_mtime,
                    "play_strategy": "unsupported",
                    "probe_status": "error",
                    "probe_error": err_msg[:400],
                    "probed_at": now_utc8_str(),
                }
                self._upsert_stream_cache(conn, rec)
                rec["_log_file"] = log_file
                return meta, rec, False

            hw_ok = (
                vaapi_ready
                if vaapi_ready is not None
                else (
                    detect_vaapi_available()
                    if self.settings.ffmpeg_hwaccel != "cpu"
                    else False
                )
            )
            strategy = decide_play_strategy(
                meta["ext"],
                parsed,
                hwaccel_mode=self.settings.ffmpeg_hwaccel,
                vaapi_ready=hw_ok,
            )
            probe_status = "ok" if strategy != "unsupported" else "unsupported"
            probe_error = None if strategy != "unsupported" else "未偵測到有效的視訊串流軌"
            rec = {
                "file_id": int(file_id),
                "size_bytes": cur_size,
                "mtime_ns": cur_mtime,
                **parsed,
                "play_strategy": strategy,
                "probe_status": probe_status,
                "probe_error": probe_error,
                "probed_at": now_utc8_str(),
            }
            self._upsert_stream_cache(conn, rec)
            if probe_status != "ok":
                rec["_log_file"] = write_stream_log(
                    self.settings,
                    "WARNING",
                    f"判定不支援串流 file_id={file_id} file={meta['filename']} ext={meta['ext']} reason={probe_error}",
                )
            return meta, rec, False
        finally:
            conn.close()

    def _spawn_hls_process(
        self,
        meta: dict[str, Any],
        stream_info: dict[str, Any],
        strategy: str,
        *,
        quality: str = "original",
        start_sec: float = 0.0,
    ) -> tuple[_HlsSession | None, str]:
        if shutil.which("ffmpeg") is None:
            return None, "系統未安裝 ffmpeg，無法進行串流封裝或轉碼"

        self._evict_if_full()
        self._ensure_reaper()

        sid = f"str_{uuid.uuid4().hex[:12]}"
        work_dir = Path(self.settings.hls_tmp_dir) / sid
        work_dir.mkdir(parents=True, exist_ok=True)

        cmd = _build_ffmpeg_command(
            meta["abs_path"],
            work_dir,
            strategy,
            stream_info,
            quality=quality,
            start_sec=start_sec,
        )
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
            )
        except Exception as exc:
            shutil.rmtree(work_dir, ignore_errors=True)
            return None, f"啟動 ffmpeg 失敗：{exc}"

        stderr_tail: deque[str] = deque(maxlen=40)

        def _drain_stderr() -> None:
            assert proc.stderr is not None
            try:
                for line in proc.stderr:
                    s = line.strip()
                    if s:
                        stderr_tail.append(s)
            except Exception:
                pass

        threading.Thread(target=_drain_stderr, name=f"eva-fferr-{sid}", daemon=True).start()

        playlist = work_dir / "index.m3u8"
        deadline = time.monotonic() + _PLAYLIST_READY_TIMEOUT_SEC
        ready = False
        while time.monotonic() < deadline:
            if playlist.is_file() and (work_dir / "seg_00000.ts").is_file():
                try:
                    if playlist.stat().st_size > 0 and (work_dir / "seg_00000.ts").stat().st_size > 0:
                        ready = True
                        break
                except OSError:
                    pass
            if proc.poll() is not None:
                break
            time.sleep(0.2)

        if not ready:
            rc = proc.poll()
            if rc is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=2)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
                rc = proc.poll()
            err_detail = " | ".join(list(stderr_tail)[-8:]) or f"ffmpeg exit={rc}"
            shutil.rmtree(work_dir, ignore_errors=True)
            return None, err_detail[:600]

        now = time.monotonic()
        sess = _HlsSession(
            session_id=sid,
            file_id=int(meta["file_id"]),
            video_id=int(meta["video_id"]),
            filename=str(meta["filename"]),
            strategy=strategy,
            work_dir=work_dir,
            proc=proc,
            stderr_tail=stderr_tail,
            created_at=now,
            last_access=now,
        )
        with self._lock:
            self._sessions[sid] = sess
        return sess, ""

    def start_play_session(
        self,
        file_id: int,
        *,
        force_reprobe: bool = False,
        quality: str = "original",
        start_sec: float = 0.0,
        probe_runner: Callable[[Path], dict[str, Any]] | None = None,
        vaapi_ready: bool | None = None,
    ) -> dict[str, Any]:
        """建立播放工作階段（Direct Play 直出或 HLS 即時封裝／轉碼，支援三段畫質與續播）。"""
        if self.readonly:
            raise PermissionError("目前為唯讀查詢模式，已停用線上播放功能")

        clean_quality = normalize_quality(quality)
        # 先驗證 start_sec 格式，取得 duration_sec 後再精準夾值
        normalize_start_sec(start_sec)

        meta, info, cache_hit = self.probe_and_cache(
            file_id,
            force_reprobe=force_reprobe,
            probe_runner=probe_runner,
            vaapi_ready=vaapi_ready,
        )
        log_file = info.pop("_log_file", None)
        clean_start = normalize_start_sec(start_sec, info.get("duration_sec"))
        base_strategy = str(info.get("play_strategy") or "unsupported")

        if info.get("probe_status") != "ok" or base_strategy == "unsupported":
            return {
                "playable": False,
                "file_id": int(file_id),
                "video_id": int(meta["video_id"]),
                "canonical_code": meta.get("canonical_code"),
                "filename": meta["filename"],
                "strategy": "unsupported",
                "mode_label": STRATEGY_LABELS["unsupported"],
                "quality": clean_quality,
                "start_sec": clean_start,
                "cache_hit": cache_hit,
                "stream_url": None,
                "session_id": None,
                "mime_type": None,
                "reason": info.get("probe_error") or "此影片格式或編碼暫不支援線上播放",
                "log_file": log_file,
                "stream_info": info,
            }

        strategy = base_strategy
        if clean_quality in ("720p", "480p"):
            hw_ok = (
                vaapi_ready
                if vaapi_ready is not None
                else (
                    detect_vaapi_available()
                    if self.settings.ffmpeg_hwaccel != "cpu"
                    else False
                )
            )
            strategy = (
                "transcode_gpu_hls"
                if (self.settings.ffmpeg_hwaccel != "cpu" and hw_ok)
                else "transcode_cpu_hls"
            )

        def _fmt_mode_label(st_name: str) -> str:
            base = STRATEGY_LABELS.get(st_name, st_name)
            return f"{base} · {clean_quality}" if clean_quality in ("720p", "480p") else base

        if strategy == "direct":
            return {
                "playable": True,
                "file_id": int(file_id),
                "video_id": int(meta["video_id"]),
                "canonical_code": meta.get("canonical_code"),
                "filename": meta["filename"],
                "strategy": "direct",
                "mode_label": _fmt_mode_label("direct"),
                "quality": clean_quality,
                "start_sec": clean_start,
                "cache_hit": cache_hit,
                "stream_url": f"/api/media/{int(file_id)}/stream",
                "session_id": None,
                "mime_type": _guess_direct_mime(meta["ext"]),
                "reason": None,
                "log_file": None,
                "stream_info": info,
            }

        sess, err = self._spawn_hls_process(
            meta,
            info,
            strategy,
            quality=clean_quality,
            start_sec=clean_start,
        )
        if sess is None and strategy == "transcode_gpu_hls":
            write_stream_log(
                self.settings,
                "WARNING",
                f"GPU 轉碼啟動失敗，自動降級 CPU file_id={file_id} file={meta['filename']} "
                f"quality={clean_quality} start_sec={clean_start} vcodec={info.get('video_codec')} err={err}",
            )
            strategy = "transcode_cpu_hls"
            sess, err = self._spawn_hls_process(
                meta,
                info,
                strategy,
                quality=clean_quality,
                start_sec=clean_start,
            )

        if sess is None:
            lf = write_stream_log(
                self.settings,
                "ERROR",
                f"HLS 串流啟動失敗 file_id={file_id} file={meta['filename']} ext={meta['ext']} "
                f"quality={clean_quality} start_sec={clean_start} "
                f"vcodec={info.get('video_codec')} acodec={info.get('audio_codec')} "
                f"strategy={strategy} err={err}",
            )
            return {
                "playable": False,
                "file_id": int(file_id),
                "video_id": int(meta["video_id"]),
                "canonical_code": meta.get("canonical_code"),
                "filename": meta["filename"],
                "strategy": "unsupported",
                "mode_label": STRATEGY_LABELS["unsupported"],
                "quality": clean_quality,
                "start_sec": clean_start,
                "cache_hit": cache_hit,
                "stream_url": None,
                "session_id": None,
                "mime_type": None,
                "reason": "影片解碼或轉碼啟動失敗（已記錄除錯日誌）",
                "log_file": lf,
                "stream_info": info,
            }

        return {
            "playable": True,
            "file_id": int(file_id),
            "video_id": int(meta["video_id"]),
            "canonical_code": meta.get("canonical_code"),
            "filename": meta["filename"],
            "strategy": strategy,
            "mode_label": _fmt_mode_label(strategy),
            "quality": clean_quality,
            "start_sec": clean_start,
            "cache_hit": cache_hit,
            "stream_url": f"/api/stream/{sess.session_id}/index.m3u8",
            "session_id": sess.session_id,
            "mime_type": "application/vnd.apple.mpegurl",
            "reason": None,
            "log_file": None,
            "stream_info": info,
        }

    def resolve_direct_file(self, file_id: int) -> tuple[Path, str]:
        if self.readonly:
            raise PermissionError("目前為唯讀查詢模式，已停用線上播放功能")
        conn = connect_db(self.settings.db_path, busy_timeout_ms=self.settings.busy_timeout_ms, read_only=True)
        try:
            meta = _resolve_media_file_row(conn, self.settings, file_id)
        finally:
            conn.close()
        abs_path: Path = meta["abs_path"]
        if not abs_path.is_file():
            raise FileNotFoundError("儲存池未掛載或影片檔案不存在")
        return abs_path, _guess_direct_mime(meta["ext"])

    def get_hls_file(self, session_id: str, filename: str) -> tuple[Path, str]:
        if self.readonly:
            raise PermissionError("目前為唯讀查詢模式，已停用線上播放功能")
        if not _SESSION_ID_RE.match(session_id):
            raise LookupError("無效的串流會話識別碼")
        if filename != "index.m3u8" and not _HLS_SEGMENT_RE.match(filename):
            raise PermissionError("非法的 HLS 資源檔名")
        with self._lock:
            sess = self._sessions.get(session_id)
            if sess is None:
                raise LookupError("串流會話不存在或已結束")
            sess.last_access = time.monotonic()
            work_dir = sess.work_dir

        target = (work_dir / filename).resolve()
        try:
            target.relative_to(work_dir.resolve())
        except Exception as exc:
            raise PermissionError("禁止存取會話目錄以外的檔案") from exc
        if not target.is_file():
            raise FileNotFoundError("HLS 分片尚未就緒或不存在")

        mime = (
            "application/vnd.apple.mpegurl"
            if filename.endswith(".m3u8")
            else ("video/mp2t" if filename.endswith(".ts") else "video/iso.segment")
        )
        return target, mime

    def heartbeat(self, session_id: str) -> dict[str, Any]:
        if self.readonly:
            raise PermissionError("目前為唯讀查詢模式，已停用線上播放功能")
        with self._lock:
            sess = self._sessions.get(session_id)
            if sess is None:
                raise LookupError("串流會話不存在或已結束")
            sess.last_access = time.monotonic()
            alive = sess.proc.poll() is None
            return {
                "ok": True,
                "session_id": session_id,
                "running": alive,
                "strategy": sess.strategy,
            }

    def close_session(self, session_id: str) -> dict[str, Any]:
        if self.readonly:
            raise PermissionError("目前為唯讀查詢模式，已停用線上播放功能")
        closed = self._terminate_session(session_id, reason="closed")
        return {"ok": True, "session_id": session_id, "closed": closed}
