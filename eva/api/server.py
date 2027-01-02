"""零外部依賴 ThreadingHTTPServer REST API 與 SPA 靜態資源託管伺服器。"""

from __future__ import annotations

import gzip
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import re
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from eva.api.service import EvaService
from eva.core.logger import EvaLogger
from eva.core.settings import EvaSettings, PROJECT_ROOT, load_settings

_VIDEO_ID_RE = re.compile(r"^/api/videos/(\d+)$")
_MEDIA_THUMB_RE = re.compile(r"^/api/media/(\d+)/thumb$")
_MEDIA_PLAY_SESSION_RE = re.compile(r"^/api/media/(\d+)/play-session$")
_MEDIA_STREAM_RE = re.compile(r"^/api/media/(\d+)/stream$")
_STREAM_ASSET_RE = re.compile(r"^/api/stream/([A-Za-z0-9_]+)/([A-Za-z0-9_.-]+)$")
_STREAM_HEARTBEAT_RE = re.compile(r"^/api/stream/([A-Za-z0-9_]+)/heartbeat$")
_STREAM_SESSION_RE = re.compile(r"^/api/stream/([A-Za-z0-9_]+)$")
_VIDEO_INTAKE_PREVIEW_RE = re.compile(r"^/api/videos/(\d+)/intake-preview$")
_VIDEO_INTAKE_RE = re.compile(r"^/api/videos/(\d+)/intake$")
_VIDEO_COVER_FILL_RE = re.compile(r"^/api/videos/(\d+)/cover-from-url$")
_VIDEO_FAVORITE_RE = re.compile(r"^/api/videos/(\d+)/favorite$")
_JOB_ID_RE = re.compile(r"^/api/jobs/(\d+)$")
_PILOT_IMPORT_TASK_RE = re.compile(r"^/api/pilot/import/([A-Za-z0-9_-]+)$")


def _qs_first(qs: dict[str, list[str]], key: str, default: str = "") -> str:
    vals = qs.get(key)
    return vals[0] if vals else default


def _qs_bool(qs: dict[str, list[str]], key: str) -> bool:
    val = _qs_first(qs, key, "").strip().lower()
    return val in ("1", "true", "yes", "on")


def _qs_int(qs: dict[str, list[str]], key: str, default: int) -> int:
    raw = _qs_first(qs, key, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"參數 {key} 必須為整數：{raw}") from exc


class EvaHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        service: EvaService,
        static_dir: Path,
        logger: EvaLogger,
    ) -> None:
        self.service = service
        self.static_dir = static_dir.resolve()
        self.logger = logger
        super().__init__(server_address, EvaRequestHandler)

    def server_close(self) -> None:
        try:
            self.service.shutdown_streams()
        except Exception:
            pass
        super().server_close()


class EvaRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        # 透過 EvaLogger 統一格式化輸出，避免預設 stderr 雜訊
        srv: EvaHTTPServer = self.server  # type: ignore[assignment]
        srv.logger.debug(f"{self.address_string()} {format % args}")

    def _accepts_gzip(self) -> bool:
        ae = self.headers.get("Accept-Encoding", "")
        return "gzip" in ae.lower()

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
        *,
        extra_headers: dict[str, str] | None = None,
        allow_gzip: bool = True,
    ) -> None:
        payload = body
        use_gzip = allow_gzip and len(body) >= 512 and self._accepts_gzip()
        if use_gzip:
            payload = gzip.compress(body, compresslevel=5)

        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, If-None-Match, Range")
        if use_gzip:
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)

    def _send_file_range(
        self,
        file_path: Path,
        content_type: str,
        *,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        """分塊串流檔案並支援標準 HTTP 206 Partial Content（Range）。"""
        total_size = int(file_path.stat().st_size)
        range_hdr = (self.headers.get("Range") or "").strip()
        start = 0
        end = total_size - 1
        status = HTTPStatus.OK

        if range_hdr and total_size > 0:
            m = re.match(r"^bytes=(\d*)-(\d*)$", range_hdr)
            if not m or (not m.group(1) and not m.group(2)):
                self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                self.send_header("Content-Range", f"bytes */{total_size}")
                self.send_header("Content-Length", "0")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                return
            if m.group(1) and m.group(2):
                start = int(m.group(1))
                end = int(m.group(2))
            elif m.group(1):
                start = int(m.group(1))
                end = total_size - 1
            else:
                suffix = int(m.group(2))
                start = max(0, total_size - suffix)
                end = total_size - 1

            if start >= total_size or end < start:
                self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                self.send_header("Content-Range", f"bytes */{total_size}")
                self.send_header("Content-Length", "0")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                return
            end = min(end, total_size - 1)
            status = HTTPStatus.PARTIAL_CONTENT

        content_len = 0 if total_size == 0 else (end - start + 1)
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(content_len))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, If-None-Match, Range")
        if status == HTTPStatus.PARTIAL_CONTENT:
            self.send_header("Content-Range", f"bytes {start}-{end}/{total_size}")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()

        if self.command == "HEAD" or content_len == 0:
            return

        chunk_size = 512 * 1024
        remaining = content_len
        try:
            with file_path.open("rb") as fh:
                fh.seek(start)
                while remaining > 0:
                    data = fh.read(min(chunk_size, remaining))
                    if not data:
                        break
                    self.wfile.write(data)
                    remaining -= len(data)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # 瀏覽器拖曳進度條或關閉播放器時會主動中斷舊連線，屬正常行為
            return

    def _send_json(self, status: int, data: Any) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8")

    def _send_error_json(self, status: int, message: str) -> None:
        self._send_json(status, {"error": message})

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        if length > 2 * 1024 * 1024:
            raise ValueError("請求內容過大（超過 2MB）")
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception as exc:
            raise ValueError("無效的 JSON 請求內容") from exc
        if not isinstance(data, dict):
            raise ValueError("JSON 請求主體必須為物件")
        return data

    def do_OPTIONS(self) -> None:
        self._send_bytes(HTTPStatus.NO_CONTENT, b"", "text/plain; charset=utf-8", allow_gzip=False)

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        srv: EvaHTTPServer = self.server  # type: ignore[assignment]
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        qs = parse_qs(parsed.query, keep_blank_values=False)

        try:
            if path == "/api/health":
                self._send_json(HTTPStatus.OK, srv.service.get_health())
                return

            if path == "/api/stats/overview":
                self._send_json(HTTPStatus.OK, srv.service.get_overview_stats())
                return

            if path == "/api/ops/hot-facets":
                res = srv.service.get_hot_facets(
                    q=_qs_first(qs, "q"),
                    limit=_qs_int(qs, "limit", 60),
                )
                self._send_json(HTTPStatus.OK, res)
                return

            if path == "/api/actors/top":
                data = srv.service.get_top_actors(
                    q=_qs_first(qs, "q"),
                    limit=_qs_int(qs, "limit", 30),
                )
                self._send_json(HTTPStatus.OK, {"items": data})
                return

            if path == "/api/search":
                res = srv.service.search_videos(
                    q=_qs_first(qs, "q"),
                    date_from=_qs_first(qs, "date_from"),
                    date_to=_qs_first(qs, "date_to"),
                    stock=_qs_first(qs, "stock", "all"),
                    has_magnet=_qs_first(qs, "has_magnet"),
                    code_status=_qs_first(qs, "code_status"),
                    root_code=_qs_first(qs, "root_code"),
                    is_ch_sub=_qs_bool(qs, "is_ch_sub"),
                    is_4k=_qs_bool(qs, "is_4k"),
                    is_uncensored=_qs_bool(qs, "is_uncensored"),
                    is_ltx=_qs_bool(qs, "is_ltx"),
                    multi_file=_qs_bool(qs, "multi_file"),
                    code_only=_qs_bool(qs, "code_only"),
                    has_cover=_qs_bool(qs, "has_cover"),
                    is_locked=_qs_bool(qs, "is_locked"),
                    is_favorite=_qs_bool(qs, "is_favorite"),
                    code_prefix=_qs_first(qs, "code_prefix") or ("FC2" if _qs_bool(qs, "is_fc2") else ""),
                    actor=_qs_first(qs, "actor"),
                    maker=_qs_first(qs, "maker"),
                    series=_qs_first(qs, "series"),
                    sort=_qs_first(qs, "sort", "release_desc"),
                    page=_qs_int(qs, "page", 1),
                    page_size=_qs_int(qs, "page_size", 24),
                )
                self._send_json(HTTPStatus.OK, res)
                return

            m_vid = _VIDEO_ID_RE.match(path)
            if m_vid:
                detail = srv.service.get_video_detail(int(m_vid.group(1)))
                if detail is None:
                    self._send_error_json(HTTPStatus.NOT_FOUND, "找不到指定的作品")
                    return
                self._send_json(HTTPStatus.OK, detail)
                return

            m_stream = _MEDIA_STREAM_RE.match(path)
            if m_stream:
                if srv.service.readonly:
                    self._send_error_json(HTTPStatus.FORBIDDEN, "目前為唯讀查詢模式，已停用線上播放功能")
                    return
                try:
                    file_path, mime = srv.service.resolve_direct_stream_file(int(m_stream.group(1)))
                except FileNotFoundError as exc:
                    self._send_error_json(HTTPStatus.NOT_FOUND, str(exc))
                    return
                self._send_file_range(file_path, mime, extra_headers={"Cache-Control": "no-store"})
                return

            m_hls = _STREAM_ASSET_RE.match(path)
            if m_hls:
                if srv.service.readonly:
                    self._send_error_json(HTTPStatus.FORBIDDEN, "目前為唯讀查詢模式，已停用線上播放功能")
                    return
                try:
                    asset_path, mime = srv.service.get_hls_asset(m_hls.group(1), m_hls.group(2))
                except FileNotFoundError as exc:
                    self._send_error_json(HTTPStatus.NOT_FOUND, str(exc))
                    return
                cache_ctrl = "no-store" if asset_path.name.endswith(".m3u8") else "public, max-age=3600"
                self._send_file_range(asset_path, mime, extra_headers={"Cache-Control": cache_ctrl})
                return

            m_thumb = _MEDIA_THUMB_RE.match(path)
            if m_thumb:
                width = _qs_int(qs, "w", 480)
                ver = _qs_first(qs, "v").strip()
                cache_control = (
                    "public, max-age=604800, immutable"
                    if ver
                    else "public, max-age=0, must-revalidate"
                )
                cover = srv.service.get_cover_bytes(int(m_thumb.group(1)), width=width)
                if cover is None:
                    self._send_error_json(HTTPStatus.NOT_FOUND, "找不到封面圖片")
                    return
                data_bytes, mime, etag = cover
                inm = (self.headers.get("If-None-Match") or "").strip().strip('"')
                if inm == etag:
                    self.send_response(HTTPStatus.NOT_MODIFIED)
                    self.send_header("ETag", f'"{etag}"')
                    self.send_header("Cache-Control", cache_control)
                    self.end_headers()
                    return
                self._send_bytes(
                    HTTPStatus.OK,
                    data_bytes,
                    mime,
                    extra_headers={
                        "ETag": f'"{etag}"',
                        "Cache-Control": cache_control,
                    },
                    allow_gzip=False,
                )
                return

            m_iprev = _VIDEO_INTAKE_PREVIEW_RE.match(path)
            if m_iprev:
                res = srv.service.preview_intake(int(m_iprev.group(1)))
                self._send_json(HTTPStatus.OK, res)
                return

            if path == "/api/jobs":
                res = srv.service.list_transfer_jobs(
                    q=_qs_first(qs, "q"),
                    status=_qs_first(qs, "status", "all"),
                    target_root=_qs_first(qs, "target_root"),
                    page=_qs_int(qs, "page", 1),
                    page_size=_qs_int(qs, "page_size", 20),
                )
                self._send_json(HTTPStatus.OK, res)
                return

            m_job = _JOB_ID_RE.match(path)
            if m_job:
                job = srv.service.get_transfer_job(int(m_job.group(1)))
                if job is None:
                    self._send_error_json(HTTPStatus.NOT_FOUND, "找不到指定的搬移任務")
                    return
                self._send_json(HTTPStatus.OK, job)
                return

            if path == "/api/pilot/cover-proxy":
                img_bytes, mime = srv.service.pilot_proxy_cover(_qs_first(qs, "url"))
                self._send_bytes(
                    HTTPStatus.OK,
                    img_bytes,
                    mime,
                    extra_headers={"Cache-Control": "private, max-age=3600"},
                    allow_gzip=False,
                )
                return

            m_ptask = _PILOT_IMPORT_TASK_RE.match(path)
            if m_ptask:
                task = srv.service.pilot_get_import_task(m_ptask.group(1))
                if task is None:
                    self._send_error_json(HTTPStatus.NOT_FOUND, "找不到指定的匯入任務")
                    return
                self._send_json(HTTPStatus.OK, task)
                return

            if path.startswith("/api/"):
                self._send_error_json(HTTPStatus.NOT_FOUND, f"未知 API 端點：{path}")
                return

            self._serve_static(path)
        except PermissionError as exc:
            self._send_error_json(HTTPStatus.FORBIDDEN, str(exc))
        except ValueError as exc:
            self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc))
        except LookupError as exc:
            self._send_error_json(HTTPStatus.NOT_FOUND, str(exc))
        except Exception as exc:
            srv.logger.error(f"處理 GET {path} 發生例外：{type(exc).__name__}: {exc}")
            self._send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, "伺服器內部錯誤")

    def do_PATCH(self) -> None:
        srv: EvaHTTPServer = self.server  # type: ignore[assignment]
        if srv.service.readonly:
            self._send_error_json(HTTPStatus.FORBIDDEN, "目前為唯讀查詢模式，已停用管理與寫入操作")
            return
        path = unquote(urlparse(self.path).path)
        try:
            m_vid = _VIDEO_ID_RE.match(path)
            if m_vid:
                payload = self._read_json_body()
                updated = srv.service.patch_video(int(m_vid.group(1)), payload)
                if updated is None:
                    self._send_error_json(HTTPStatus.NOT_FOUND, "找不到指定的作品")
                    return
                self._send_json(HTTPStatus.OK, updated)
                return
            self._send_error_json(HTTPStatus.NOT_FOUND, f"未知 PATCH 端點：{path}")
        except PermissionError as exc:
            self._send_error_json(HTTPStatus.FORBIDDEN, str(exc))
        except ValueError as exc:
            self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc))
        except Exception as exc:
            srv.logger.error(f"處理 PATCH {path} 發生例外：{type(exc).__name__}: {exc}")
            self._send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, "伺服器內部錯誤")

    def do_POST(self) -> None:
        srv: EvaHTTPServer = self.server  # type: ignore[assignment]
        if srv.service.readonly:
            self._send_error_json(HTTPStatus.FORBIDDEN, "目前為唯讀查詢模式，已停用管理與寫入操作")
            return
        path = unquote(urlparse(self.path).path)
        try:
            if path == "/api/ops/backup":
                res = srv.service.create_backup()
                self._send_json(HTTPStatus.OK, res)
                return

            if path == "/api/ops/series/translate":
                payload = self._read_json_body()
                raw_limit = payload.get("limit")
                limit_val: int | None = None
                if raw_limit is not None and str(raw_limit).strip() != "":
                    try:
                        parsed_lim = int(raw_limit)
                        limit_val = parsed_lim if parsed_lim > 0 else None
                    except (TypeError, ValueError) as exc:
                        raise ValueError("limit 必須為正整數") from exc
                res = srv.service.translate_missing_series_now(limit=limit_val)
                self._send_json(HTTPStatus.OK, res)
                return

            if path == "/api/ops/mounts/refresh":
                srv.service.refresh_mount_snapshot(clear_overrides=True)
                self._send_json(HTTPStatus.OK, srv.service.get_overview_stats())
                return

            if path == "/api/ops/mounts/simulate":
                payload = self._read_json_body()
                raw_online = payload.get("online")
                online_val: bool | None = None if raw_online is None else bool(raw_online)
                res = srv.service.set_mount_override(str(payload.get("root_code") or ""), online_val)
                self._send_json(HTTPStatus.OK, res)
                return

            if path == "/api/downloads/submit":
                payload = self._read_json_body()
                raw_vid = payload.get("video_id")
                vid_val: int | None = None
                if raw_vid is not None and str(raw_vid).strip() != "":
                    try:
                        vid_val = int(raw_vid)
                    except (TypeError, ValueError) as exc:
                        raise ValueError("video_id 必須為整數") from exc
                res = srv.service.submit_magnet_download(
                    tool=str(payload.get("tool") or ""),
                    magnet_uri=str(payload.get("magnet_uri") or ""),
                    video_id=vid_val,
                    code=str(payload.get("code") or ""),
                )
                self._send_json(HTTPStatus.OK, res)
                return

            m_fav = _VIDEO_FAVORITE_RE.match(path)
            if m_fav:
                payload = self._read_json_body()
                if "is_favorite" not in payload:
                    raise ValueError("缺少 is_favorite 參數")
                res = srv.service.set_video_favorite(
                    int(m_fav.group(1)),
                    bool(payload.get("is_favorite")),
                )
                if res is None:
                    self._send_error_json(HTTPStatus.NOT_FOUND, "找不到指定的作品")
                    return
                self._send_json(HTTPStatus.OK, res)
                return

            m_cov = _VIDEO_COVER_FILL_RE.match(path)
            if m_cov:
                payload = self._read_json_body()
                cover_url = str(payload.get("cover_url") or "").strip()
                res = srv.service.fill_video_cover_from_url(
                    int(m_cov.group(1)),
                    cover_url=cover_url,
                )
                self._send_json(HTTPStatus.OK, res)
                return

            m_intake = _VIDEO_INTAKE_RE.match(path)
            if m_intake:
                payload = self._read_json_body()
                raw_paths = payload.get("source_rel_paths")
                if not isinstance(raw_paths, list):
                    raise ValueError("source_rel_paths 必須為字串陣列")
                res = srv.service.submit_intake(
                    int(m_intake.group(1)),
                    source_rel_paths=[str(p) for p in raw_paths],
                    cleanup_source=bool(payload.get("cleanup_source", True)),
                    sync=bool(payload.get("sync", False)),
                )
                self._send_json(HTTPStatus.OK, res)
                return

            if path == "/api/pilot/search":
                payload = self._read_json_body()
                res = srv.service.pilot_search(
                    mode=str(payload.get("mode") or "code"),
                    query=str(payload.get("query") or ""),
                    limit=int(payload.get("limit") or 10 if str(payload.get("mode") or "").lower() in ("topnew", "tophot") else payload.get("limit") or 30),
                )
                self._send_json(HTTPStatus.OK, res)
                return

            if path == "/api/pilot/metadata-lookup":
                payload = self._read_json_body()
                res = srv.service.pilot_metadata_lookup(
                    code=str(payload.get("code") or ""),
                )
                self._send_json(HTTPStatus.OK, res)
                return

            if path == "/api/pilot/import":
                payload = self._read_json_body()
                raw_items = payload.get("items")
                if not isinstance(raw_items, list):
                    raise ValueError("items 必須為物件陣列")
                res = srv.service.pilot_start_import(
                    items=raw_items,
                    download_cover=bool(payload.get("download_cover", True)),
                    sync=bool(payload.get("sync", False)),
                )
                self._send_json(HTTPStatus.OK, res)
                return

            m_ps = _MEDIA_PLAY_SESSION_RE.match(path)
            if m_ps:
                payload = self._read_json_body()
                res = srv.service.create_play_session(
                    int(m_ps.group(1)),
                    force_reprobe=bool(payload.get("force_reprobe", False)),
                    quality=str(payload.get("quality") or "original"),
                    start_sec=payload.get("start_sec", 0.0),
                )
                self._send_json(HTTPStatus.OK, res)
                return

            m_hb = _STREAM_HEARTBEAT_RE.match(path)
            if m_hb:
                res = srv.service.heartbeat_stream_session(m_hb.group(1))
                self._send_json(HTTPStatus.OK, res)
                return

            self._send_error_json(HTTPStatus.NOT_FOUND, f"未知 POST 端點：{path}")
        except PermissionError as exc:
            self._send_error_json(HTTPStatus.FORBIDDEN, str(exc))
        except ValueError as exc:
            self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc))
        except LookupError as exc:
            self._send_error_json(HTTPStatus.NOT_FOUND, str(exc))
        except RuntimeError as exc:
            self._send_error_json(HTTPStatus.BAD_GATEWAY, str(exc))
        except Exception as exc:
            srv.logger.error(f"處理 POST {path} 發生例外：{type(exc).__name__}: {exc}")
            self._send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, "伺服器內部錯誤")

    def do_DELETE(self) -> None:
        srv: EvaHTTPServer = self.server  # type: ignore[assignment]
        if srv.service.readonly:
            self._send_error_json(HTTPStatus.FORBIDDEN, "目前為唯讀查詢模式，已停用線上播放功能")
            return
        path = unquote(urlparse(self.path).path)
        try:
            m_sess = _STREAM_SESSION_RE.match(path)
            if m_sess:
                res = srv.service.close_stream_session(m_sess.group(1))
                self._send_json(HTTPStatus.OK, res)
                return
            self._send_error_json(HTTPStatus.NOT_FOUND, f"未知 DELETE 端點：{path}")
        except PermissionError as exc:
            self._send_error_json(HTTPStatus.FORBIDDEN, str(exc))
        except LookupError as exc:
            self._send_error_json(HTTPStatus.NOT_FOUND, str(exc))
        except Exception as exc:
            srv.logger.error(f"處理 DELETE {path} 發生例外：{type(exc).__name__}: {exc}")
            self._send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, "伺服器內部錯誤")

    def _serve_static(self, req_path: str) -> None:
        srv: EvaHTTPServer = self.server  # type: ignore[assignment]
        static_dir = srv.static_dir
        rel = req_path.lstrip("/") or "index.html"
        target = (static_dir / rel).resolve()
        try:
            target.relative_to(static_dir)
        except Exception:
            self._send_error_json(HTTPStatus.FORBIDDEN, "禁止存取此路徑")
            return

        if not target.is_file():
            # SPA 前端路由回退至 index.html（靜態副檔名缺失仍回傳 404）
            if "." in Path(rel).name and not rel.endswith(".html"):
                self._send_error_json(HTTPStatus.NOT_FOUND, "找不到靜態資源")
                return
            target = static_dir / "index.html"
            if not target.is_file():
                self._send_bytes(
                    HTTPStatus.OK,
                    "<!doctype html><html lang='zh-Hant'><meta charset='utf-8'><title>小姐姐狂想曲</title><body style='font-family:sans-serif;padding:2rem'><h1>小姐姐狂想曲 API 執行中</h1><p>前端尚未建置至 web-react/dist，請於 web-react 目錄執行 npm install && npm run build。</p></body></html>".encode("utf-8"),
                    "text/html; charset=utf-8",
                )
                return

        mime, _ = mimetypes.guess_type(str(target))
        if not mime:
            if target.suffix == ".js":
                mime = "application/javascript; charset=utf-8"
            elif target.suffix == ".css":
                mime = "text/css; charset=utf-8"
            else:
                mime = "application/octet-stream"
        elif mime.startswith("text/") or mime in ("application/javascript", "application/json", "image/svg+xml"):
            mime = f"{mime}; charset=utf-8"

        cache_ctrl = (
            "public, max-age=31536000, immutable"
            if "/assets/" in f"/{rel}"
            else "no-cache"
        )
        self._send_bytes(
            HTTPStatus.OK,
            target.read_bytes(),
            mime,
            extra_headers={"Cache-Control": cache_ctrl},
            allow_gzip=not mime.startswith(("image/", "video/", "audio/")),
        )


def create_server(
    *,
    host: str = "0.0.0.0",
    port: int = 8787,
    settings: EvaSettings | None = None,
    static_dir: Path | None = None,
    logger: EvaLogger | None = None,
    readonly: bool | None = None,
) -> EvaHTTPServer:
    cfg = settings or load_settings()
    log = logger or EvaLogger(program="eva-web", min_level="info")
    cfg.register_secrets(log)
    svc = EvaService(cfg, readonly=readonly)
    if static_dir is None:
        dist_dir = PROJECT_ROOT / "web-react" / "dist"
        fallback_dir = PROJECT_ROOT / "web"
        static_dir = dist_dir if (dist_dir / "index.html").is_file() else fallback_dir
    return EvaHTTPServer((host, port), svc, static_dir, log)
