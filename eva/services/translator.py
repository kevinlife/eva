"""系列（Series）免費自動翻譯服務（純標準庫，免金鑰雙端點 Fallback）。

翻譯策略：
1. 主力（支援批次）：Google Chrome 字典擴充套件端點
   https://clients5.google.com/translate_a/t?client=dict-chrome-ex&sl=auto&tl=zh-TW&q=...
   每批 URL 編碼長度上限 6,000 bytes；若回傳筆數不符自動退回逐筆查詢防錯位。
2. 備援（單筆）：MyMemory 公開端點
   https://api.mymemory.translated.net/get?q=...&langpair=ja|zh-TW
3. 寫入 series_translations 一律採用 INSERT OR IGNORE，絕不覆蓋既有人工精修譯文。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import threading
from typing import Any, Callable, Iterable, Sequence
import unicodedata
import urllib.parse
import urllib.request

from eva.core.db import connect_db, ensure_series_translations_table

GOOGLE_ORIGIN = "https://clients5.google.com"
MYMEMORY_ORIGIN = "https://api.mymemory.translated.net"
GOOGLE_BATCH_URL_BYTES = 6000
MAX_TEXT_LENGTH = 500
MYMEMORY_FALLBACK_MAX = 20
DEFAULT_TARGET = "zh-TW"

_TRANSLATE_LOCK = threading.Lock()


def _now_utc8() -> str:
    return datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")


def _clean_text(value: object) -> str:
    if not isinstance(value, str):
        return ""
    text = " ".join(unicodedata.normalize("NFKC", value).split())
    return text[:MAX_TEXT_LENGTH]


def _build_opener(proxy: str = "") -> urllib.request.OpenerDirector:
    handlers: list[urllib.request.BaseHandler] = []
    if proxy and proxy.strip():
        handlers.append(urllib.request.ProxyHandler({"http": proxy.strip(), "https": proxy.strip()}))
    return urllib.request.build_opener(*handlers)


def _fetch_text(
    url: str,
    *,
    timeout: float = 15.0,
    max_bytes: int = 512 * 1024,
    proxy: str = "",
) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json, text/plain, */*",
        },
        method="GET",
    )
    opener = _build_opener(proxy)
    with opener.open(req, timeout=timeout) as resp:
        raw = resp.read(max_bytes + 1)
        if len(raw) > max_bytes:
            raise ValueError("翻譯端點回應過大")
        return raw.decode("utf-8", errors="replace")


def _google_request(
    texts: Sequence[str],
    *,
    target: str = DEFAULT_TARGET,
    timeout: float = 15.0,
    proxy: str = "",
    fetch_fn: Callable[[str], str] | None = None,
) -> dict[str, str]:
    if not texts:
        return {}
    query = "&".join(f"q={urllib.parse.quote(t, safe='')}" for t in texts)
    url = (
        f"{GOOGLE_ORIGIN}/translate_a/t?client=dict-chrome-ex"
        f"&sl=auto&tl={urllib.parse.quote(target, safe='')}&{query}"
    )
    fetcher = fetch_fn or (lambda u: _fetch_text(u, timeout=timeout, max_bytes=512 * 1024, proxy=proxy))
    try:
        body = fetcher(url)
        payload = json.loads(body)
    except Exception:
        return {}

    if not isinstance(payload, list):
        return {}

    if len(payload) != len(texts):
        if len(texts) == 1:
            return {}
        out: dict[str, str] = {}
        for t in texts:
            out.update(
                _google_request(
                    [t],
                    target=target,
                    timeout=timeout,
                    proxy=proxy,
                    fetch_fn=fetch_fn,
                )
            )
        return out

    out: dict[str, str] = {}
    for orig, item in zip(texts, payload):
        val = item[0] if isinstance(item, list) and item else item
        if isinstance(val, str) and val.strip():
            out[orig] = " ".join(val.split())[: MAX_TEXT_LENGTH * 2]
    return out


def _translate_google_batched(
    texts: Sequence[str],
    *,
    target: str = DEFAULT_TARGET,
    timeout: float = 15.0,
    proxy: str = "",
    fetch_fn: Callable[[str], str] | None = None,
) -> dict[str, str]:
    out: dict[str, str] = {}
    chunk: list[str] = []
    size = 0
    for t in texts:
        encoded = len(urllib.parse.quote(t, safe="")) + 3
        if chunk and size + encoded > GOOGLE_BATCH_URL_BYTES:
            out.update(
                _google_request(chunk, target=target, timeout=timeout, proxy=proxy, fetch_fn=fetch_fn)
            )
            chunk, size = [], 0
        chunk.append(t)
        size += encoded
    if chunk:
        out.update(
            _google_request(chunk, target=target, timeout=timeout, proxy=proxy, fetch_fn=fetch_fn)
        )
    return out


def _translate_mymemory_one(
    text: str,
    *,
    target: str = DEFAULT_TARGET,
    timeout: float = 15.0,
    proxy: str = "",
    fetch_fn: Callable[[str], str] | None = None,
) -> str | None:
    pair = f"ja|{target}"
    url = (
        f"{MYMEMORY_ORIGIN}/get?q={urllib.parse.quote(text[:500], safe='')}"
        f"&langpair={urllib.parse.quote(pair, safe='')}"
    )
    fetcher = fetch_fn or (lambda u: _fetch_text(u, timeout=timeout, max_bytes=256 * 1024, proxy=proxy))
    try:
        payload = json.loads(fetcher(url))
    except Exception:
        return None
    if not isinstance(payload, dict) or str(payload.get("responseStatus")) != "200":
        return None
    data = payload.get("responseData")
    val = data.get("translatedText") if isinstance(data, dict) else None
    if isinstance(val, str) and val.strip():
        return " ".join(val.split())[: MAX_TEXT_LENGTH * 2]
    return None


def translate_texts_zh_tw(
    texts: Sequence[str],
    *,
    target: str = DEFAULT_TARGET,
    timeout: float = 15.0,
    proxy: str = "",
    fetch_fn: Callable[[str], str] | None = None,
) -> dict[str, tuple[str, str]]:
    """將文字列表翻譯為繁體中文，回傳 {原文: (譯文, provider)}。"""
    orig_to_clean: dict[str, str] = {}
    for raw in texts:
        orig = str(raw or "").strip()
        if not orig or orig == "-":
            continue
        cleaned = _clean_text(orig)
        if not cleaned:
            continue
        orig_to_clean[orig] = cleaned

    if not orig_to_clean:
        return {}

    unique_cleaned = list(dict.fromkeys(orig_to_clean.values()))
    google_map = _translate_google_batched(
        unique_cleaned,
        target=target,
        timeout=timeout,
        proxy=proxy,
        fetch_fn=fetch_fn,
    )

    clean_res: dict[str, tuple[str, str]] = {}
    for c in unique_cleaned:
        if c in google_map:
            clean_res[c] = (google_map[c], "google")

    missing = [c for c in unique_cleaned if c not in clean_res]
    for c in missing[:MYMEMORY_FALLBACK_MAX]:
        val = _translate_mymemory_one(
            c, target=target, timeout=timeout, proxy=proxy, fetch_fn=fetch_fn
        )
        if val:
            clean_res[c] = (val, "mymemory")

    out: dict[str, tuple[str, str]] = {}
    for orig, cleaned in orig_to_clean.items():
        if cleaned in clean_res:
            out[orig] = clean_res[cleaned]
    return out


def find_missing_series(
    conn: sqlite3.Connection,
    *,
    candidate_names: Iterable[str] | None = None,
    limit: int | None = None,
) -> list[str]:
    """找出尚未建立繁體中文對照的系列名稱清單。"""
    table_exists = (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='series_translations'"
        ).fetchone()
        is not None
    )

    if candidate_names is not None:
        cleaned = list(
            dict.fromkeys(
                str(n).strip()
                for n in candidate_names
                if n is not None and str(n).strip() not in ("", "-")
            )
        )
        if not cleaned:
            return []
        if not table_exists:
            return cleaned[:limit] if (limit and limit > 0) else cleaned
        existing: set[str] = set()
        for start in range(0, len(cleaned), 200):
            chunk = cleaned[start : start + 200]
            ph = ",".join("?" for _ in chunk)
            rows = conn.execute(
                f"SELECT series_name FROM series_translations WHERE series_name IN ({ph})",
                chunk,
            ).fetchall()
            existing.update(str(r[0]) for r in rows)
        missing = [n for n in cleaned if n not in existing]
        return missing[:limit] if (limit and limit > 0) else missing

    if table_exists:
        sql = """
            SELECT TRIM(v.series) AS s, COUNT(*) AS cnt
            FROM videos v
            LEFT JOIN series_translations st ON st.series_name = TRIM(v.series)
            WHERE v.merged_into_video_id IS NULL
              AND v.series IS NOT NULL
              AND TRIM(v.series) NOT IN ('', '-')
              AND st.series_name IS NULL
            GROUP BY TRIM(v.series)
            ORDER BY cnt DESC, s ASC
        """
    else:
        sql = """
            SELECT TRIM(v.series) AS s, COUNT(*) AS cnt
            FROM videos v
            WHERE v.merged_into_video_id IS NULL
              AND v.series IS NOT NULL
              AND TRIM(v.series) NOT IN ('', '-')
            GROUP BY TRIM(v.series)
            ORDER BY cnt DESC, s ASC
        """

    params: list[Any] = []
    if limit and limit > 0:
        sql += " LIMIT ?"
        params.append(int(limit))
    return [str(r[0]) for r in conn.execute(sql, params).fetchall()]


def count_untranslated_series(conn: sqlite3.Connection) -> int:
    """快速計算目前 videos 中尚未翻譯的系列總數（唯讀查詢）。"""
    table_exists = (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='series_translations'"
        ).fetchone()
        is not None
    )
    if table_exists:
        row = conn.execute(
            """
            SELECT COUNT(DISTINCT TRIM(v.series))
            FROM videos v
            LEFT JOIN series_translations st ON st.series_name = TRIM(v.series)
            WHERE v.merged_into_video_id IS NULL
              AND v.series IS NOT NULL
              AND TRIM(v.series) NOT IN ('', '-')
              AND st.series_name IS NULL
            """
        ).fetchone()
    else:
        row = conn.execute(
            """
            SELECT COUNT(DISTINCT TRIM(v.series))
            FROM videos v
            WHERE v.merged_into_video_id IS NULL
              AND v.series IS NOT NULL
              AND TRIM(v.series) NOT IN ('', '-')
            """
        ).fetchone()
    return int(row[0] or 0) if row else 0


def translate_missing_series(
    db_path: Path | str,
    *,
    candidate_names: Iterable[str] | None = None,
    limit: int | None = None,
    dry_run: bool = False,
    busy_timeout_ms: int = 10000,
    timeout: float = 15.0,
    proxy: str = "",
    logger: Any = None,
    translator_fn: Callable[[Sequence[str]], dict[str, tuple[str, str]]] | None = None,
) -> dict[str, Any]:
    """掃描並補齊未翻譯的系列至 series_translations（INSERT OR IGNORE，不覆蓋既有譯文）。"""
    db_p = Path(db_path)
    conn = connect_db(db_p, busy_timeout_ms=busy_timeout_ms, read_only=dry_run)
    try:
        total_missing = (
            len(find_missing_series(conn, candidate_names=candidate_names))
            if candidate_names is not None
            else count_untranslated_series(conn)
        )
        targets = find_missing_series(conn, candidate_names=candidate_names, limit=limit)
    finally:
        conn.close()

    if not targets:
        return {
            "missing_total": total_missing,
            "attempted": 0,
            "translated": 0,
            "failed": 0,
            "dry_run": dry_run,
            "items": [],
        }

    if dry_run:
        return {
            "missing_total": total_missing,
            "attempted": len(targets),
            "translated": 0,
            "failed": 0,
            "dry_run": True,
            "items": [{"series_name": s, "name_zh": None, "provider": None} for s in targets],
        }

    try:
        if translator_fn is not None:
            translated_map = translator_fn(targets)
        else:
            translated_map = translate_texts_zh_tw(targets, timeout=timeout, proxy=proxy)
    except Exception as exc:
        if logger is not None:
            logger.warning(f"免費系列翻譯呼叫失敗（略過不影響主流程）：{type(exc).__name__}: {exc}")
        return {
            "missing_total": total_missing,
            "attempted": len(targets),
            "translated": 0,
            "failed": len(targets),
            "dry_run": False,
            "items": [],
        }

    now_str = _now_utc8()
    rows_to_insert: list[tuple[str, str, str, str]] = []
    items_out: list[dict[str, Any]] = []
    for s in targets:
        pair = translated_map.get(s)
        if pair and pair[0].strip():
            zh, prov = pair[0].strip(), (pair[1] or "google").strip()
            rows_to_insert.append((s, zh, now_str, prov))
            items_out.append({"series_name": s, "name_zh": zh, "provider": prov})

    written = 0
    if rows_to_insert:
        with _TRANSLATE_LOCK:
            wconn = connect_db(db_p, busy_timeout_ms=busy_timeout_ms, read_only=False)
            try:
                with wconn:
                    ensure_series_translations_table(wconn)
                    before = wconn.total_changes
                    wconn.executemany(
                        """
                        INSERT OR IGNORE INTO series_translations (series_name, name_zh, updated_at, provider)
                        VALUES (?, ?, ?, ?)
                        """,
                        rows_to_insert,
                    )
                    written = wconn.total_changes - before
            finally:
                wconn.close()

    failed = len(targets) - len(rows_to_insert)
    if logger is not None and rows_to_insert:
        logger.info(
            f"自動補齊未翻譯系列：新增 {written} 筆（送翻 {len(targets)} 筆，失敗 {failed} 筆）"
        )
    elif logger is not None and failed > 0:
        logger.warning(f"未翻譯系列補齊失敗 {failed}/{len(targets)} 筆（將於下次補洞重試）")

    return {
        "missing_total": total_missing,
        "attempted": len(targets),
        "translated": written,
        "failed": failed,
        "dry_run": False,
        "items": items_out,
    }


def trigger_auto_translate_series_async(
    settings: Any,
    candidate_names: Iterable[str],
    *,
    logger: Any = None,
) -> None:
    """於背景執行緒非阻塞補翻新寫入的系列，絕不影響主請求回應。"""
    if getattr(settings, "readonly", False):
        return
    if not getattr(settings, "auto_translate_series", True):
        return
    names = [
        str(n).strip()
        for n in candidate_names
        if n is not None and str(n).strip() not in ("", "-")
    ]
    if not names:
        return

    def _worker() -> None:
        try:
            translate_missing_series(
                settings.db_path,
                candidate_names=names,
                dry_run=False,
                busy_timeout_ms=int(getattr(settings, "busy_timeout_ms", 10000)),
                timeout=min(15.0, float(getattr(settings, "http_timeout_sec", 25))),
                proxy=str(getattr(settings, "http_proxy", "") or ""),
                logger=logger,
            )
        except Exception as exc:
            if logger is not None:
                logger.warning(f"背景系列自動翻譯發生例外：{type(exc).__name__}: {exc}")

    t = threading.Thread(target=_worker, name="eva-series-translator", daemon=True)
    t.start()
