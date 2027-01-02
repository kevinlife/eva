"""FC2DB / FC2 官方來源插件（專供 FC2 / FC2-PPV 番號使用）。

查詢順序：
1. fc2cmadb.com/articles/{id}（fc2ppvdb 現行鏡像，內嵌 JSON）
2. adult.contents.fc2.com/article/{id}/（FC2 官方 OpenGraph 備援）
註：fc2ppvdb.com 目前原站憑證異常 (HTTP 526)，fc2db.com 回傳 403，故改用可直連來源。
"""

from __future__ import annotations

import html as html_lib
import json
import re
from typing import TYPE_CHECKING

from eva.sources.base import BaseMetadataSource, EnrichResult, ParsedMetadata
from eva.sources.common import HttpClient, upgrade_cover_url

if TYPE_CHECKING:
    from eva.core.logger import EvaLogger
    from eva.core.settings import EvaSettings

_FC2_ID_RE = re.compile(r"^FC2(?:[-_ ]?PPV)?[-_ ]?(\d{5,8})$", re.IGNORECASE)
_CMADB_JSON_RE = re.compile(r'(\{"title":.*?"video_id":\s*\d+[^}]*\})', re.DOTALL)
_CMADB_TITLE_RE = re.compile(r'"title"\s*:\s*("(?:\\.|[^"\\])*")')
_CMADB_DATE_RE = re.compile(r'"release_date"\s*:\s*"(\d{4}-\d{2}-\d{2})"')
_CMADB_IMG_RE = re.compile(r'"image_url"\s*:\s*("(?:\\.|[^"\\])*")')
_CMADB_UNC_IMG_RE = re.compile(r'"uncensored_image"\s*:\s*("(?:\\.|[^"\\])*")')
_CMADB_WRITER_RE = re.compile(r'"writer"\s*:\s*\{[^{}]*"name"\s*:\s*("(?:\\.|[^"\\])*")')
_CMADB_ACTRESS_RE = re.compile(r'"actress(?:es)?"\s*:\s*\[([^\]]*)\]')
_CMADB_NAME_RE = re.compile(r'"name"\s*:\s*("(?:\\.|[^"\\])*")')

_OG_META_RE = re.compile(
    r'<meta[^>]+property=["\']og:([^"\']+)["\'][^>]+content=["\']([^"\']*)["\']',
    re.IGNORECASE,
)
_FC2_SELLER_RE = re.compile(r"by\s*<a[^>]*>([^<]+)</a>", re.IGNORECASE)
_FC2_DATE_RE = re.compile(r"(\d{4})/(\d{2})/(\d{2})")


def extract_fc2_id(canonical_code: str) -> str | None:
    """從 FC2-PPV-952551 或 FC2-724769 抽取純數字 ID。"""
    m = _FC2_ID_RE.match((canonical_code or "").strip())
    return m.group(1) if m else None


def _json_str(raw: str | None) -> str | None:
    if not raw:
        return None
    try:
        val = json.loads(raw)
        return str(val).strip() or None
    except Exception:
        return None


def parse_fc2cmadb_html(page_html: str, canonical_code: str, source_url: str) -> ParsedMetadata | None:
    """純函式解析 fc2cmadb.com/articles/{id} 頁面內嵌 JSON。"""
    if not page_html or '"video_id"' not in page_html:
        return None
    m_title = _CMADB_TITLE_RE.search(page_html)
    m_date = _CMADB_DATE_RE.search(page_html)
    m_img = _CMADB_IMG_RE.search(page_html)
    m_unc_img = _CMADB_UNC_IMG_RE.search(page_html)
    m_writer = _CMADB_WRITER_RE.search(page_html)

    title = _json_str(m_title.group(1)) if m_title else None
    release_date = m_date.group(1) if m_date else None
    cover_url = _json_str(m_img.group(1)) if m_img else None
    if not cover_url and m_unc_img:
        cover_url = _json_str(m_unc_img.group(1))
    if cover_url:
        cover_url = upgrade_cover_url(cover_url)
    maker = _json_str(m_writer.group(1)) if m_writer else None

    actors: list[str] = []
    m_act = _CMADB_ACTRESS_RE.search(page_html)
    if m_act:
        for nm in _CMADB_NAME_RE.findall(m_act.group(1)):
            s = _json_str(nm)
            if s and s not in actors:
                actors.append(s)

    meta = ParsedMetadata(
        source="fc2db",
        raw_code=canonical_code,
        title=title,
        release_date=release_date,
        actors=actors,
        maker=maker,
        source_url=source_url,
        cover_url=cover_url,
    )
    return meta if (meta.has_core_fields() or meta.cover_url) else None


def parse_fc2_official_html(page_html: str, canonical_code: str, source_url: str) -> ParsedMetadata | None:
    """純函式解析 FC2 官方商品頁 OpenGraph Metadata。"""
    if not page_html or "お探しの商品が見つかりませんでした" in page_html:
        return None
    og = {k.lower(): html_lib.unescape(v).strip() for k, v in _OG_META_RE.findall(page_html)}
    title = og.get("title") or None
    if title:
        title = re.sub(r"^FC2-PPV-\d+\s*", "", title, flags=re.IGNORECASE).strip() or title
    cover_url = og.get("image") or None
    if cover_url:
        cover_url = upgrade_cover_url(cover_url)
    m_seller = _FC2_SELLER_RE.search(page_html)
    maker = html_lib.unescape(m_seller.group(1)).strip() if m_seller else None
    m_date = _FC2_DATE_RE.search(page_html)
    release_date = f"{m_date.group(1)}-{m_date.group(2)}-{m_date.group(3)}" if m_date else None

    meta = ParsedMetadata(
        source="fc2_official",
        raw_code=canonical_code,
        title=title,
        release_date=release_date,
        maker=maker,
        source_url=source_url,
        cover_url=cover_url,
    )
    return meta if (meta.has_core_fields() or meta.cover_url) else None


class Fc2DbSource(BaseMetadataSource):
    """FC2DB（fc2cmadb.com 鏡像）＋ FC2 官方備援來源。"""

    source_name = "fc2db"

    def __init__(self, settings: EvaSettings, logger: EvaLogger | None = None) -> None:
        self.logger = logger
        self.client = HttpClient(
            timeout=settings.http_timeout_sec,
            delay_sec=max(0.5, settings.request_delay_sec),
            proxy=settings.http_proxy,
            use_cookies=False,
            retries=1,
        )

    def fetch_by_code(self, canonical_code: str, *, fetch_magnets: bool = False) -> EnrichResult | None:
        fc2_id = extract_fc2_id(canonical_code)
        if not fc2_id:
            return None

        # 1. fc2cmadb.com（fc2ppvdb 現行可用鏡像）
        url_cmadb = f"https://fc2cmadb.com/articles/{fc2_id}"
        try:
            body = self.client.request_text(
                url_cmadb, headers={"Accept-Language": "ja,zh-TW;q=0.9"}
            )
            meta = parse_fc2cmadb_html(body, canonical_code, url_cmadb)
            if meta is not None:
                return EnrichResult(metadata=meta, magnets=[])
        except Exception as exc:
            if self.logger:
                self.logger.debug(f"fc2cmadb 查詢失敗 ({canonical_code})：{type(exc).__name__}")

        # 2. FC2 官方頁面備援
        url_official = f"https://adult.contents.fc2.com/article/{fc2_id}/"
        try:
            body = self.client.request_text(
                url_official, headers={"Accept-Language": "ja,zh-TW;q=0.9"}
            )
            meta = parse_fc2_official_html(body, canonical_code, url_official)
            if meta is not None:
                return EnrichResult(metadata=meta, magnets=[])
        except Exception as exc:
            if self.logger:
                self.logger.debug(f"FC2 官方查詢失敗 ({canonical_code})：{type(exc).__name__}")

        return None
