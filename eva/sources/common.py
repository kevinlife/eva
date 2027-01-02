"""多來源共用 HTTP 工具（Proxy、CookieJar、限速、重試、防敏感輸出與封面下載驗證）。"""

from __future__ import annotations

import http.cookiejar
import json
import os
from pathlib import Path
import re
import struct
import time
import urllib.error
import urllib.request

DEFAULT_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)

_JAVBUS_THUMB_RE = re.compile(
    r"(https?://[^/]+/pics/)thumb/([^/.?#]+)\.(jpg|jpeg|png|webp)(\?.*)?$",
    re.IGNORECASE,
)
_JDBSTATIC_THUMB_RE = re.compile(
    r"(https?://[^/]*jdbstatic\.com/)thumbs/(.+)$",
    re.IGNORECASE,
)
_FC2_THUMB_RE = re.compile(
    r"https?://contents-thumbnail\d*\.fc2\.com/w\d+/(storage\d+\.contents\.fc2\.com/.+)$",
    re.IGNORECASE,
)


def upgrade_cover_url(url: str) -> str:
    """將已知的縮圖網址自動升級為高解析度大圖網址。

    目前支援：
    - JavBus: /pics/thumb/{id}.jpg -> /pics/cover/{id}_b.jpg
    - JavDB (jdbstatic): /thumbs/... -> /covers/...
    - FC2: contents-thumbnail2.fc2.com/w276/storage*.contents.fc2.com/... -> https://storage*.contents.fc2.com/...
    """
    raw = str(url or "").strip()
    if not raw:
        return raw
    m = _JAVBUS_THUMB_RE.match(raw)
    if m:
        prefix, img_id, ext, qs = m.groups()
        return f"{prefix}cover/{img_id}_b.{ext}{qs or ''}"
    m_jdb = _JDBSTATIC_THUMB_RE.match(raw)
    if m_jdb:
        return f"{m_jdb.group(1)}covers/{m_jdb.group(2)}"
    m_fc2 = _FC2_THUMB_RE.match(raw)
    if m_fc2:
        return f"https://{m_fc2.group(1)}"
    return raw


def get_image_dimensions(data: bytes) -> tuple[int, int] | None:
    """純標準函式庫解析 JPEG / PNG / WebP 寬高，失敗回傳 None。"""
    if not data or len(data) < 16:
        return None
    # PNG
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        w, h = struct.unpack(">II", data[16:24])
        return (int(w), int(h)) if w > 0 and h > 0 else None
    # JPEG
    if data[:2] == b"\xff\xd8":
        i = 2
        n = len(data)
        while i < n:
            if data[i] != 0xFF:
                break
            while i < n and data[i] == 0xFF:
                i += 1
            if i >= n:
                break
            marker = data[i]
            i += 1
            if marker in (0xD8, 0xD9):
                continue
            if i + 2 > n:
                break
            seg_len = struct.unpack(">H", data[i : i + 2])[0]
            if marker in (0xC0, 0xC1, 0xC2):
                if i + 7 <= n:
                    h, w = struct.unpack(">HH", data[i + 3 : i + 7])
                    return (int(w), int(h)) if w > 0 and h > 0 else None
                break
            if seg_len < 2:
                break
            i += seg_len
        return None
    # WebP
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP" and len(data) >= 30:
        chunk = data[12:16]
        if chunk == b"VP8X" and len(data) >= 30:
            w = 1 + int.from_bytes(data[24:27], "little")
            h = 1 + int.from_bytes(data[27:30], "little")
            return (w, h)
        if chunk == b"VP8 " and len(data) >= 30:
            w = struct.unpack("<H", data[26:28])[0] & 0x3FFF
            h = struct.unpack("<H", data[28:30])[0] & 0x3FFF
            return (int(w), int(h)) if w > 0 and h > 0 else None
        if chunk == b"VP8L" and len(data) >= 25:
            b0, b1, b2, b3 = data[21], data[22], data[23], data[24]
            w = 1 + (((b1 & 0x3F) << 8) | b0)
            h = 1 + (((b3 & 0x0F) << 10) | (b2 << 2) | ((b1 & 0xC0) >> 6))
            return (w, h)
    return None


def is_valid_image_bytes(
    data: bytes,
    min_bytes: int = 5120,
    min_width: int = 0,
) -> tuple[bool, str]:
    """驗證圖片 magic bytes、最小檔案大小與最小寬度，防止存入錯誤頁或小縮圖。"""
    if len(data) < min_bytes:
        return False, f"檔案過小 ({len(data)} bytes < {min_bytes} bytes)"
    if data[:3] == b"\xff\xd8\xff":
        ext = ".jpg"
    elif data[:8] == b"\x89PNG\r\n\x1a\n":
        ext = ".png"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        ext = ".webp"
    else:
        return False, "非有效 JPG/PNG/WebP 圖片格式"

    if min_width > 0:
        dims = get_image_dimensions(data)
        if dims is not None and dims[0] < min_width:
            return False, f"圖片解析度過小 ({dims[0]}x{dims[1]}，寬需 >= {min_width}px)"
    return True, ext


class HttpClient:
    """共用 HTTP 用戶端（零外部依賴，支援 Cookie、Proxy、自動節流與重試）。"""

    def __init__(
        self,
        *,
        timeout: int = 25,
        delay_sec: float = 0.5,
        proxy: str = "",
        use_cookies: bool = False,
        user_agent: str = DEFAULT_UA,
        retries: int = 2,
    ) -> None:
        self.timeout = timeout
        self.delay_sec = max(0.0, float(delay_sec))
        self.user_agent = user_agent
        self.retries = max(0, int(retries))
        self._last_req_ts = 0.0

        handlers: list[urllib.request.BaseHandler] = []
        if use_cookies:
            self.cookie_jar = http.cookiejar.CookieJar()
            handlers.append(urllib.request.HTTPCookieProcessor(self.cookie_jar))
        else:
            self.cookie_jar = None
        if proxy:
            handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        self.opener = urllib.request.build_opener(*handlers)

    def _throttle(self) -> None:
        if self.delay_sec <= 0:
            return
        elapsed = time.monotonic() - self._last_req_ts
        if elapsed < self.delay_sec:
            time.sleep(self.delay_sec - elapsed)
        self._last_req_ts = time.monotonic()

    def request_bytes(
        self,
        url: str,
        *,
        method: str = "GET",
        data: bytes | None = None,
        headers: dict[str, str] | None = None,
        timeout: int | None = None,
        throttle: bool = True,
    ) -> tuple[int, dict[str, str], bytes]:
        hdrs = {"User-Agent": self.user_agent}
        if headers:
            hdrs.update(headers)
        last_exc: Exception | None = None
        for attempt in range(self.retries + 1):
            if throttle:
                self._throttle()
            req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
            try:
                with self.opener.open(req, timeout=timeout or self.timeout) as resp:
                    resp_headers = {k.lower(): v for k, v in resp.headers.items()}
                    return resp.status, resp_headers, resp.read()
            except urllib.error.HTTPError as exc:
                if exc.code in (429, 502, 503, 504) and attempt < self.retries:
                    time.sleep(1.5 * (attempt + 1))
                    last_exc = exc
                    continue
                raise
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                if attempt < self.retries:
                    time.sleep(1.0 * (attempt + 1))
                    last_exc = exc
                    continue
                raise
        assert last_exc is not None
        raise last_exc

    def request_text(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        timeout: int | None = None,
    ) -> str:
        _, _, body = self.request_bytes(url, headers=headers, timeout=timeout)
        return body.decode("utf-8", errors="replace")

    def request_json(
        self,
        url: str,
        *,
        method: str = "GET",
        payload: dict | None = None,
        headers: dict[str, str] | None = None,
        timeout: int | None = None,
        throttle: bool = False,
    ) -> dict:
        hdrs = {"Accept": "application/json"}
        if headers:
            hdrs.update(headers)
        raw_data = None
        if payload is not None:
            raw_data = json.dumps(payload).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        _, _, body = self.request_bytes(
            url, method=method, data=raw_data, headers=hdrs, timeout=timeout, throttle=throttle
        )
        txt = body.decode("utf-8", errors="replace")
        return json.loads(txt) if txt.strip() else {}


def download_and_validate_cover(
    client: HttpClient,
    url: str,
    dst_path: Path,
    *,
    referer: str | None = None,
    min_bytes: int = 25000,
    min_width: int = 400,
) -> tuple[bool, int, str]:
    """下載高解析度封面圖片並驗證格式、最小大小與最小寬度，以 .eva_tmp 原子寫入。

    若傳入縮圖網址（如 JavBus /pics/thumb/...），會自動優先嘗試升級後之大圖網址。
    回傳 (ok, size_bytes, detail_or_error)。
    """
    upgraded = upgrade_cover_url(url)
    candidates = [upgraded] if upgraded == url else [upgraded, url]

    last_err = "未知錯誤"
    last_len = 0
    for cand_url in candidates:
        headers = {"Accept": "image/avif,image/webp,image/png,image/jpeg,*/*"}
        if referer:
            headers["Referer"] = referer
        elif "javbus.com" in cand_url:
            headers["Referer"] = "https://www.javbus.com/"
        elif "jdbstatic.com" in cand_url:
            headers["Referer"] = "https://javdb.com/"
        elif "fc2db.net" in cand_url:
            headers["Referer"] = "https://fc2db.net/"
        try:
            status, _, data = client.request_bytes(cand_url, headers=headers, throttle=True)
        except Exception as exc:
            last_err = f"下載失敗 ({cand_url})：{type(exc).__name__}: {exc}"
            continue

        if status != 200:
            last_err = f"HTTP 狀態碼非 200：{status}"
            continue

        last_len = len(data)
        effective_min_bytes = (
            min(min_bytes, 10000)
            if (data[:4] == b"RIFF" and data[8:12] == b"WEBP")
            else min_bytes
        )
        ok, info = is_valid_image_bytes(data, min_bytes=effective_min_bytes, min_width=min_width)
        if not ok:
            last_err = info
            continue

        dst_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst_path.parent / f".{dst_path.name}.eva_tmp"
        try:
            tmp.write_bytes(data)
            os.replace(tmp, dst_path)
        except Exception as exc:
            tmp.unlink(missing_ok=True)
            return False, 0, f"寫入失敗：{exc}"
        dims = get_image_dimensions(data)
        dim_str = f"{dims[0]}x{dims[1]}" if dims else "unknown"
        return True, len(data), f"{info} ({dim_str})"

    return False, last_len, last_err
