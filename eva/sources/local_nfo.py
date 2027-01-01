"""本機 .nfo (Kodi/Emby/Jellyfin XML) 與 Arzon .txt 解析器（零網路成本）。"""

from __future__ import annotations

from pathlib import Path
import re
import xml.etree.ElementTree as ET

from eva.sources.base import ParsedMetadata

_DATE_RE = re.compile(r"(\d{4})[-/年.](\d{1,2})[-/月.](\d{1,2})")


def _norm_date(raw: str | None) -> str | None:
    if not raw:
        return None
    m = _DATE_RE.search(raw)
    if not m:
        return None
    return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"


def parse_nfo_file(path: Path) -> ParsedMetadata | None:
    """解析 Kodi/Emby/Jellyfin .nfo XML 檔案。"""
    try:
        root = ET.parse(path).getroot()
    except Exception:
        return None

    def first_text(*tags: str) -> str | None:
        for t in tags:
            el = root.find(t)
            if el is not None and el.text and el.text.strip():
                return el.text.strip()
        return None

    actors = [
        el.text.strip()
        for el in root.findall("actor/name")
        if el.text and el.text.strip()
    ]
    return ParsedMetadata(
        source="local_nfo",
        raw_code=first_text("num", "id", "uniqueid"),
        title=first_text("title"),
        original_title=first_text("originaltitle"),
        release_date=_norm_date(first_text("premiered", "releasedate")),
        actors=actors,
        director=first_text("director"),
        maker=first_text("studio", "maker", "label"),
        series=first_text("set"),
        source_url=first_text("website"),
        cover_url=first_text("poster", "thumb"),
    )


def parse_arzon_txt_file(path: Path) -> ParsedMetadata | None:
    """解析 Arzon .txt 鍵值中繼資料檔。"""
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    text = None
    for enc in ("utf-8-sig", "utf-8", "cp932", "cp950", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if not text:
        return None

    kv: dict[str, str] = {}
    for line in text.splitlines():
        m = re.match(r"^\s*([^:=\s]{1,12})\s*[:=：]\s*(.+?)\s*$", line)
        if m:
            kv[m.group(1).strip()] = m.group(2).strip().strip("[]")

    raw_code = kv.get("品番") or kv.get("番號") or kv.get("番号")
    title = kv.get("タイトル") or kv.get("標題") or kv.get("Title")
    maker = kv.get("メーカー") or kv.get("片商")
    director = kv.get("監督") or kv.get("導演")
    rdate = _norm_date(kv.get("発売日") or kv.get("發行日期"))
    act_raw = kv.get("AV女優") or kv.get("女優") or kv.get("演員") or ""
    actors = [a.strip() for a in re.split(r"[,、/／\s]+", act_raw) if a.strip()]

    if not any((raw_code, title, maker, director, rdate, actors)):
        return None
    return ParsedMetadata(
        source="local_txt",
        raw_code=raw_code,
        title=title,
        release_date=rdate,
        actors=actors,
        director=director,
        maker=maker,
    )
