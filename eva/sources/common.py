"""多來源共用 HTTP 工具（Proxy、CookieJar、限速、重試、防敏感輸出與封面下載驗證）。"""

from __future__ import annotations

import http.cookiejar
import json
import os
from pathlib import Path
import time
import urllib.error
import urllib.request

DEFAULT_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)


def is_valid_image_bytes(data: bytes, min_bytes: int = 5120) -> tuple[bool, str]:
    """驗證圖片 magic bytes 與最小檔案大小，防止存入錯誤頁或防盜鏈占位圖。"""
    if len(data) < min_bytes:
        return False, f"檔案過小 ({len(data)} bytes)"
    if data[:3] == b"\xff\xd8\xff":
        return True, ".jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return True, ".png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return True, ".webp"
    return False, "非有效 JPG/PNG/WebP 圖片格式"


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
    min_bytes: int = 5120,
) -> tuple[bool, int, str]:
    """下載封面圖片並驗證格式與大小，以 .eva_tmp 原子寫入。

    回傳 (ok, size_bytes, detail_or_error)。
    """
    headers = {"Accept": "image/avif,image/webp,image/png,image/jpeg,*/*"}
    if referer:
        headers["Referer"] = referer
    try:
        status, _, data = client.request_bytes(url, headers=headers, throttle=True)
    except Exception as exc:
        return False, 0, f"下載失敗：{type(exc).__name__}: {exc}"

    if status != 200:
        return False, 0, f"HTTP 狀態碼非 200：{status}"

    ok, info = is_valid_image_bytes(data, min_bytes=min_bytes)
    if not ok:
        return False, len(data), info

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst_path.parent / f".{dst_path.name}.eva_tmp"
    try:
        tmp.write_bytes(data)
        os.replace(tmp, dst_path)
    except Exception as exc:
        tmp.unlink(missing_ok=True)
        return False, 0, f"寫入失敗：{exc}"
    return True, len(data), info
