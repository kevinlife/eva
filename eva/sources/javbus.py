"""JavBus 直連備援來源插件（補足導演、片商、系列與大圖封面 pics/cover/*_b.jpg）。"""

from __future__ import annotations

import html as html_lib
import re
from typing import TYPE_CHECKING
from urllib.parse import urljoin

from eva.core.normalizer import clean_actors
from eva.sources.base import BaseMetadataSource, EnrichResult, ParsedMetadata
from eva.sources.common import HttpClient

if TYPE_CHECKING:
    from eva.core.logger import EvaLogger
    from eva.core.settings import EvaSettings

_TITLE_RE = re.compile(r"<h3>([^<]+)</h3>", re.I)
_COVER_RE = re.compile(r'<a[^>]+class="bigImage"[^>]+href="([^"]+)"', re.I)
_RELEASE_RE = re.compile(r'<span class="header">(?:發行日期|发行日期):</span>\s*(\d{4}-\d{2}-\d{2})', re.I)
_DIRECTOR_RE = re.compile(r'<span class="header">(?:導演|导演):</span>\s*<a[^>]*>([^<]+)</a>', re.I)
_MAKER_RE = re.compile(r'<span class="header">(?:製作商|制作商):</span>\s*<a[^>]*>([^<]+)</a>', re.I)
_SERIES_RE = re.compile(r'<span class="header">(?:系列):</span>\s*<a[^>]*>([^<]+)</a>', re.I)
_ACTOR_RE = re.compile(r'<div class="star-name">\s*<a[^>]*>([^<]+)</a>', re.I)


def parse_javbus_html(page_html: str, canonical_code: str, source_url: str) -> ParsedMetadata | None:
    """純函式解析 JavBus 詳情頁 HTML（方便單元測試）。"""
    if not page_html or ("404 Page Not Found" in page_html and "bigImage" not in page_html):
        return None
    m_title = _TITLE_RE.search(page_html)
    m_cover = _COVER_RE.search(page_html)
    m_date = _RELEASE_RE.search(page_html)
    m_dir = _DIRECTOR_RE.search(page_html)
    m_maker = _MAKER_RE.search(page_html)
    m_series = _SERIES_RE.search(page_html)
    actors = clean_actors([html_lib.unescape(a).strip() for a in _ACTOR_RE.findall(page_html)])

    title = html_lib.unescape(m_title.group(1)).strip() if m_title else None
    if title and title.upper().startswith(canonical_code.upper()):
        title = title[len(canonical_code):].strip(" -　") or title

    cover_url = urljoin(source_url, html_lib.unescape(m_cover.group(1)).strip()) if m_cover else None

    meta = ParsedMetadata(
        source="javbus",
        raw_code=canonical_code,
        title=title,
        release_date=m_date.group(1).strip() if m_date else None,
        actors=actors,
        director=html_lib.unescape(m_dir.group(1)).strip() if m_dir else None,
        maker=html_lib.unescape(m_maker.group(1)).strip() if m_maker else None,
        series=html_lib.unescape(m_series.group(1)).strip() if m_series else None,
        source_url=source_url,
        cover_url=cover_url,
    )
    return meta if (meta.has_core_fields() or meta.cover_url) else None


class JavBusSource(BaseMetadataSource):
    """直連 JavBus 詳情頁擷取 Metadata 與大圖封面。"""

    source_name = "javbus"
    BASE_URL = "https://www.javbus.com"

    def __init__(self, settings: EvaSettings, logger: EvaLogger | None = None) -> None:
        self.logger = logger
        self.client = HttpClient(
            timeout=settings.http_timeout_sec,
            delay_sec=max(0.5, settings.request_delay_sec),
            proxy=settings.http_proxy,
            use_cookies=True,
            retries=1,
        )

    def fetch_by_code(self, canonical_code: str, *, fetch_magnets: bool = False) -> EnrichResult | None:
        url = f"{self.BASE_URL}/{canonical_code}"
        try:
            page_html = self.client.request_text(url, headers={"Accept-Language": "zh-TW,zh;q=0.9,ja;q=0.8"})
        except Exception as exc:
            if self.logger:
                self.logger.debug(f"JavBus 查詢失敗 ({canonical_code})：{type(exc).__name__}")
            return None
        meta = parse_javbus_html(page_html, canonical_code, url)
        if meta is None:
            return None
        return EnrichResult(metadata=meta, magnets=[])
