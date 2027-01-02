"""JAV-Pilot 本機 API 來源插件（主力來源：整合 javbus + javdb + fanza 榜單與磁力）。

承接原 jav_pilot_db.py 全部查詢能力（tophot / topnew / id / actors），
並額外擷取 API 已回傳的 cover_url、detail_url、director、maker、series。
"""

from __future__ import annotations

import json
import re
import time
from typing import TYPE_CHECKING
import urllib.error
import urllib.parse
import urllib.request
import uuid

from eva.core.normalizer import (
    clean_actors,
    detect_4k,
    detect_chinese_sub,
    detect_ltx,
    detect_uncensored,
    extract_dn,
    extract_info_hash,
    format_size,
    parse_size_bytes,
    split_actors_str,
)
from eva.sources.base import (
    BaseDiscoverySource,
    BaseMetadataSource,
    EnrichResult,
    ParsedMagnet,
    ParsedMetadata,
)
from eva.sources.common import HttpClient, upgrade_cover_url

if TYPE_CHECKING:
    from eva.core.logger import EvaLogger
    from eva.core.settings import EvaSettings


_FC2_TITLE_PREFIX_RE = re.compile(r"^\[FC2(?:[-_ ]?PPV)?[-_ ]?\d+\]\s*", re.IGNORECASE)


def _non_empty(val: object) -> str | None:
    if val is None:
        return None
    s = str(val).strip()
    return None if s in ("", "-") else s


def parse_fetch_spec(spec: str) -> tuple[str, str, int | None]:
    """解析 --fetch 規格字串（tophot / topnew / id / actors）。"""
    raw = str(spec or "").strip()
    if not raw:
        return "tophot", "10", 10
    if ":" not in raw:
        raise ValueError(
            '格式錯誤，請使用 "tophot:<N>"、"topnew:<N>"、"id:<番號>" 或 "actors:<演員>[:<上限>]"。'
        )
    prefix, value = raw.split(":", 1)
    kind = prefix.strip().lower()
    val = value.strip()
    if kind in ("tophot", "topnew"):
        if not val.isdigit() or int(val) < 1:
            raise ValueError(f"{kind} 數量必須為正整數，收到：{val!r}")
        n = int(val)
        if n > 100:
            raise ValueError(f"{kind} 數量上限為 100，收到：{val!r}")
        return kind, str(n), n
    if kind in ("id", "code"):
        if not val:
            raise ValueError("id 番號不可為空。")
        return "id", val.upper(), None
    if kind in ("actors", "actor"):
        if ":" in val:
            name_part, limit_part = val.rsplit(":", 1)
            actor_name = name_part.strip()
            lim_str = limit_part.strip()
            if not actor_name:
                raise ValueError("actors 演員名稱不可為空。")
            if not lim_str.isdigit() or int(lim_str) < 1:
                raise ValueError(f"actors 上限必須為正整數，收到：{lim_str!r}")
            max_items = int(lim_str)
            if max_items > 999:
                raise ValueError(f"actors 上限不可超過 999，收到：{lim_str!r}")
            return "actors", actor_name, max_items
        if not val:
            raise ValueError("actors 演員名稱不可為空。")
        return "actors", val, 100
    raise ValueError(f'不支援的 fetch 前綴 "{prefix}"，請使用 "tophot:"、"topnew:"、"id:" 或 "actors:"。')


def _extract_magnet(m: dict) -> ParsedMagnet | None:
    refs = m.get("source_refs") or []
    names = [str(m.get("display_name") or m.get("name") or m.get("title") or "")]
    badges: list[str] = [str(b) for b in (m.get("badges") or [])]
    uri = str(m.get("magnet") or m.get("url") or m.get("uri") or "").strip()
    size_str = str(m.get("size") or m.get("size_label") or "").strip()
    size_b = int(m.get("size_bytes") or 0)
    info_hash = str(m.get("info_hash") or "").strip().lower()

    if isinstance(refs, list):
        for r in refs:
            if not isinstance(r, dict):
                continue
            if r.get("display_name"):
                names.append(str(r["display_name"]))
            for b in (r.get("badges") or []):
                bs = str(b)
                if bs not in badges:
                    badges.append(bs)
            if not uri and r.get("uri"):
                uri = str(r["uri"]).strip()
            if not size_str and r.get("reported_size_text"):
                size_str = str(r["reported_size_text"]).strip()
            if size_b <= 0 and r.get("reported_size_bytes"):
                try:
                    size_b = int(r["reported_size_bytes"])
                except (TypeError, ValueError):
                    pass

    if not uri:
        return None
    if size_b <= 0:
        size_b = parse_size_bytes(size_str)
    if not size_str:
        size_str = format_size(size_b)

    dn = extract_dn(uri)
    txt = " ".join(names + ([dn] if dn else []) + badges)
    is_4k = detect_4k(txt)
    is_ltx = detect_ltx(txt)
    is_sub = detect_chinese_sub(txt) or (dn != "" and detect_chinese_sub(dn))
    is_unc = detect_uncensored(txt, is_ltx=is_ltx) or (dn != "" and detect_uncensored(dn, is_ltx=is_ltx))

    return ParsedMagnet(
        info_hash=extract_info_hash(uri, info_hash),
        magnet_uri=uri,
        dn=dn,
        size_text=size_str or "-",
        size_bytes=size_b,
        is_4k=1 if is_4k else 0,
        is_ltx=1 if is_ltx else 0,
        has_ch_sub=1 if is_sub else 0,
        is_uncensored=1 if is_unc else 0,
    )


def _merge_sse_item(items: dict[str, dict], raw_item: object) -> None:
    if not isinstance(raw_item, dict):
        return
    code_key = str(raw_item.get("canonical_code") or raw_item.get("code") or "").strip().upper()
    if not code_key:
        return
    prev = items.get(code_key)
    if prev is None:
        items[code_key] = raw_item
        return
    merged = dict(prev)
    for k, v in raw_item.items():
        if k in ("magnets", "actors", "actresses"):
            if isinstance(v, list) and len(v) >= len(prev.get(k) or []):
                merged[k] = v
        elif k == "sources" and isinstance(v, list):
            if len(v) >= len(prev.get("sources") or []):
                merged[k] = v
        elif v not in (None, "", []):
            merged[k] = v
    items[code_key] = merged


def _labels_from_detail_field(val: object) -> list[str]:
    if not isinstance(val, list):
        return []
    out: list[str] = []
    for entry in val:
        if isinstance(entry, dict):
            lbl = _non_empty(entry.get("label") or entry.get("name"))
            if lbl:
                out.append(lbl)
        elif entry:
            lbl = _non_empty(entry)
            if lbl:
                out.append(lbl)
    return out


def build_enrich_result(
    source_name: str,
    code: str,
    res_list: list[dict],
    *,
    query_note: str | None = None,
    ranking_item: dict | None = None,
) -> EnrichResult:
    """從 JAV-Pilot SSE 聚合結果組裝標準化 EnrichResult（含封面網址、導演、片商、系列）。"""
    ri = ranking_item or {}
    resolved_code = code
    best_title: str | None = _non_empty(ri.get("title"))
    best_orig_title: str | None = None
    best_release: str | None = _non_empty(ri.get("release_date"))
    best_rating = ri.get("rating")
    best_votes = ri.get("votes")
    best_cover_url: str | None = None
    best_source_url: str | None = None
    directors: list[str] = []
    makers: list[str] = []
    series_list: list[str] = []
    raw_actors: list[str] = []
    mags: list[ParsedMagnet] = []

    def _prefer_cover(current: str | None, candidate: str, is_fc2_code: bool) -> str:
        if current is None:
            return candidate
        if is_fc2_code:
            cand_hi = ("fc2db.net" in candidate) or ("contents.fc2.com" in candidate)
            cur_hi = ("fc2db.net" in current) or ("contents.fc2.com" in current)
            if cand_hi and not cur_hi:
                return candidate
        else:
            if "jdbstatic.com" in candidate and "jdbstatic.com" not in current:
                return candidate
        return current

    is_fc2 = (resolved_code or code or "").upper().startswith("FC2")
    for rr in res_list:
        if not resolved_code and rr.get("code"):
            resolved_code = str(rr["code"]).strip()
            is_fc2 = resolved_code.upper().startswith("FC2")
        if best_title is None:
            best_title = _non_empty(rr.get("title"))
        if best_release is None:
            best_release = _non_empty(rr.get("release_date"))
        if isinstance(rr.get("cover"), dict):
            cand = _non_empty(rr["cover"].get("url"))
            if cand:
                best_cover_url = _prefer_cover(best_cover_url, upgrade_cover_url(cand), is_fc2)
        elif isinstance(rr.get("cover"), str):
            cand = _non_empty(rr.get("cover"))
            if cand:
                best_cover_url = _prefer_cover(best_cover_url, upgrade_cover_url(cand), is_fc2)

        for a in (rr.get("actors") or rr.get("actresses") or []):
            nm = a.get("name") if isinstance(a, dict) else a
            if nm:
                raw_actors.append(str(nm))

        # 解析各子來源 details（javbus 通常提供 maker/series/director/actors；javdb 提供 rating/votes/高清封面）
        sub_sources = rr.get("sources") or []
        for ss in sub_sources:
            if not isinstance(ss, dict):
                continue
            if best_source_url is None and ss.get("detail_url"):
                best_source_url = _non_empty(ss.get("detail_url"))
            det = ss.get("details") or {}
            if isinstance(det, dict):
                if best_orig_title is None:
                    best_orig_title = _non_empty(det.get("original_title"))
                if best_release is None:
                    best_release = _non_empty(det.get("release_date"))
                r_obj = det.get("rating")
                if isinstance(r_obj, dict):
                    if best_rating is None and r_obj.get("value") is not None:
                        best_rating = r_obj.get("value")
                    if best_votes is None and r_obj.get("votes") is not None:
                        best_votes = r_obj.get("votes")
                directors.extend(_labels_from_detail_field(det.get("directors")))
                makers.extend(_labels_from_detail_field(det.get("makers")))
                series_list.extend(_labels_from_detail_field(det.get("series")))
                raw_actors.extend(_labels_from_detail_field(det.get("actors")))

            # FC2 偏好 fc2db.net / contents.fc2.com 原圖；非 FC2 偏好 javdb 封面網址（c0.jdbstatic.com）
            for img in (ss.get("images") or []):
                if isinstance(img, dict):
                    u = _non_empty(img.get("url"))
                    if not u:
                        continue
                    best_cover_url = _prefer_cover(best_cover_url, upgrade_cover_url(u), is_fc2)

        # 舊格式相容（若頂層直接帶 rating/votes）
        if best_rating is None and isinstance(rr.get("rating"), dict):
            best_rating = rr["rating"].get("score")
            if best_votes is None:
                best_votes = rr["rating"].get("votes")
        elif best_rating is None and rr.get("rating") not in (None, "", "-"):
            best_rating = rr.get("rating")
        if best_votes is None and rr.get("votes") not in (None, "", "-"):
            best_votes = rr.get("votes")

        for m in (rr.get("magnets") or []):
            if isinstance(m, dict):
                pm = _extract_magnet(m)
                if pm:
                    mags.append(pm)

    if best_title:
        cleaned_title = _FC2_TITLE_PREFIX_RE.sub("", best_title).strip()
        if cleaned_title:
            best_title = cleaned_title

    actors_clean = clean_actors(raw_actors)
    if not actors_clean and ri.get("subtitle"):
        actors_clean = split_actors_str(str(ri.get("subtitle")))

    meta = ParsedMetadata(
        source=source_name,
        raw_code=resolved_code,
        title=best_title,
        original_title=best_orig_title,
        release_date=best_release,
        actors=actors_clean,
        director=directors[0] if directors else None,
        maker=makers[0] if makers else None,
        series=series_list[0] if series_list else None,
        source_url=best_source_url,
        cover_url=best_cover_url,
        rating=float(best_rating) if best_rating not in (None, "", "-") else None,
        votes=int(best_votes) if best_votes not in (None, "", "-") else None,
        query_note=query_note,
    )
    return EnrichResult(metadata=meta, magnets=mags)


class JavPilotSource(BaseMetadataSource, BaseDiscoverySource):
    """透過本機 JAV-Pilot HTTP/SSE API 執行探索與 Metadata/封面補完。"""

    source_name = "jav_pilot"

    def __init__(self, settings: EvaSettings, logger: EvaLogger | None = None) -> None:
        self.base_url = settings.jav_pilot_base_url.rstrip("/")
        self.username = settings.jav_pilot_username
        self.password = settings.jav_pilot_password
        self.delay_sec = settings.request_delay_sec
        self.timeout = max(30, settings.http_timeout_sec)
        self.logger = logger
        self.client = HttpClient(
            timeout=self.timeout,
            delay_sec=0.0,
            use_cookies=True,
            user_agent="eva/2.0",
            retries=1,
        )
        self._logged_in = False

    def __enter__(self) -> JavPilotSource:
        self.login()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.logout()

    def _call(self, path: str, method: str = "GET", payload: dict | None = None, timeout: int = 30) -> dict:
        headers = {"Origin": self.base_url, "Accept": "application/json"}
        return self.client.request_json(
            f"{self.base_url}{path}",
            method=method,
            payload=payload,
            headers=headers,
            timeout=timeout,
            throttle=False,
        )

    def login(self) -> None:
        if self._logged_in:
            return
        if not self.username or not self.password:
            raise RuntimeError("未取得 JAV-Pilot 帳號密碼（請確認 JAV_PILOT_ENV_PATH 或 .env 設定）。")
        self._call(
            "/api/auth/login",
            "POST",
            {"username": self.username, "password": self.password},
        )
        self._logged_in = True

    def logout(self) -> None:
        if not self._logged_in:
            return
        try:
            self._call("/api/auth/logout", "POST", {})
        except Exception:
            pass
        self._logged_in = False

    def _run_search(
        self,
        query: str,
        *,
        sources: list[str] | None = None,
        search_kind: str = "code",
        match: str = "exact",
        sort: str = "relevance",
        result_limit: int = 5,
        fetch_magnets: bool = True,
        continuation_token: str | None = None,
    ) -> dict:
        rid = f"eva-{uuid.uuid4().hex[:12]}"
        payload = {
            "request_id": rid,
            "query": query,
            "sources": sources if sources is not None else ["javbus"],
            "fetch_magnets": fetch_magnets,
            "match": match,
            "result_limit": result_limit,
            "search_kind": search_kind,
            "sort": sort,
            "filters": {},
            "semantic_refs": {},
            "continuation_token": continuation_token,
        }
        try:
            self._call("/api/search/sessions", "POST", payload)
        except urllib.error.HTTPError as e:
            err_txt = e.read().decode("utf-8", errors="replace")[:160]
            return {"error": f"create HTTP {e.code}: {err_txt}", "results": [], "errors": {}, "continuation_token": None}

        req = urllib.request.Request(
            f"{self.base_url}/api/search/sessions/stream?request_id={urllib.parse.quote(rid)}",
            headers={"Accept": "text/event-stream", "Origin": self.base_url},
        )
        items: dict[str, dict] = {}
        errors: dict = {}
        next_token: str | None = None
        can_continue = False
        with self.client.opener.open(req, timeout=90) as resp:
            cur_ev = ""
            for _ in range(500):
                raw_line = resp.readline()
                if not raw_line:
                    break
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                if line.startswith("event:"):
                    cur_ev = line[6:].strip()
                elif line.startswith("data:"):
                    try:
                        ev = json.loads(line[5:].strip())
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(ev, dict):
                        continue
                    if cur_ev == "base":
                        for x in (ev.get("results") or []):
                            _merge_sse_item(items, x)
                    elif cur_ev == "delta":
                        for x in (ev.get("delta") or []):
                            _merge_sse_item(items, x)
                    elif cur_ev == "result":
                        _merge_sse_item(items, ev.get("result") or ev)
                    elif cur_ev == "done":
                        errors = ev.get("errors") or ev.get("skipped") or {}
                        can_continue = bool(ev.get("can_continue"))
                        tok = ev.get("continuation_token")
                        next_token = str(tok) if tok else None
                        break
                    elif cur_ev == "error":
                        errors["stream"] = ev
                        break
        return {
            "results": list(items.values()),
            "errors": errors,
            "can_continue": can_continue,
            "continuation_token": next_token,
        }

    def fetch_by_code(self, canonical_code: str, *, fetch_magnets: bool = True) -> EnrichResult | None:
        """透過 javbus + javdb 聯合查詢單一番號之完整 Metadata、評分、封面與磁力（FC2 查 javdb + fc2 + fc2db）。"""
        self.login()
        target_sources = (
            ["javdb", "fc2", "fc2db"]
            if canonical_code.upper().startswith("FC2")
            else ["javbus", "javdb"]
        )
        sr = self._run_search(
            canonical_code,
            sources=target_sources,
            search_kind="code",
            match="exact",
            sort="relevance",
            result_limit=3,
            fetch_magnets=fetch_magnets,
        )
        res_list = sr.get("results") or []
        if not res_list:
            return None
        return build_enrich_result(
            "javbus",
            canonical_code,
            res_list,
            query_note=f"(Enrich: {canonical_code})",
        )

    def discover(self, spec: str) -> list[EnrichResult]:
        """依規格字串批次探索（支援 tophot / topnew / id / actors）。"""
        kind, val, spec_limit = parse_fetch_spec(spec)
        self.login()
        out: list[EnrichResult] = []
        delay = max(0.35, self.delay_sec)

        if kind == "tophot":
            limit = int(val)
            boards = [
                ("javdb", "board=javdb&period=weekly&category=censored", f"(Top {limit}, 有碼週榜)"),
                ("FANZA", "board=fanza&period=realtime&category=AV", f"(Top {limit}, AV實時榜)"),
            ]
            for source_name, qs, note in boards:
                rank = self._call(f"/api/rankings?{qs}")
                items = (rank.get("items") or [])[:limit]
                for it in items:
                    code = str(it.get("code") or "").strip()
                    if not code:
                        continue
                    sr = self._run_search(
                        code, sources=["javbus", "javdb"], search_kind="code",
                        match="exact", sort="relevance", result_limit=5, fetch_magnets=True,
                    )
                    out.append(build_enrich_result(source_name, code, sr.get("results") or [], query_note=note, ranking_item=it))
                    time.sleep(delay)

        elif kind == "topnew":
            limit = int(val)
            boards = [
                ("javdb", "board=javdb&period=daily&category=censored", f"(TopNew {limit}, 有碼日榜)"),
                ("FANZA", "board=fanza&period=daily&category=AV", f"(TopNew {limit}, AV日榜)"),
            ]
            for source_name, qs, note in boards:
                rank = self._call(f"/api/rankings?{qs}")
                dedup: dict[str, dict] = {}
                for it in (rank.get("items") or []):
                    ck = str(it.get("code") or "").strip().upper()
                    if ck and ck not in dedup:
                        dedup[ck] = it
                items = sorted(
                    dedup.values(),
                    key=lambda it: (str(it.get("release_date") or ""), int(it.get("votes") or 0)),
                    reverse=True,
                )[:limit]
                for it in items:
                    code = str(it.get("code") or "").strip()
                    sr = self._run_search(
                        code, sources=["javbus", "javdb"], search_kind="code",
                        match="exact", sort="relevance", result_limit=5, fetch_magnets=True,
                    )
                    out.append(build_enrich_result(source_name, code, sr.get("results") or [], query_note=note, ranking_item=it))
                    time.sleep(delay)

        elif kind == "id":
            res = self.fetch_by_code(val, fetch_magnets=True)
            if res is not None:
                res.metadata.query_note = f"(ID: {val})"
                out.append(res)
            elif self.logger:
                self.logger.warning(f"找不到番號 {val}")

        elif kind == "actors":
            actor_name = val
            max_items = spec_limit if spec_limit is not None else 100
            discovered: dict[str, dict] = {}
            cont: str | None = None
            max_hops = max(1, (max_items + 29) // 30)
            req_limit = min(max_items, 30)
            for hop in range(max_hops):
                sr = self._run_search(
                    actor_name, sources=["javbus"], search_kind="actor", match="auto",
                    sort="release_date_desc", result_limit=req_limit, fetch_magnets=False,
                    continuation_token=cont,
                )
                prev_cnt = len(discovered)
                for rr in (sr.get("results") or []):
                    ck = str(rr.get("canonical_code") or rr.get("code") or "").strip().upper()
                    if ck and ck not in discovered:
                        discovered[ck] = rr
                added = len(discovered) - prev_cnt
                if self.logger:
                    self.logger.info(
                        f"探索演員 {actor_name} 第 {hop + 1}/{max_hops} 頁：新增 {added}，累計 {len(discovered)}（上限 {max_items}）"
                    )
                cont = sr.get("continuation_token")
                if len(discovered) >= max_items or not sr.get("can_continue") or not cont or added == 0:
                    break
                req_limit = min(max_items, len(discovered) + 30)
                time.sleep(delay)

            note = f"(Actor: {actor_name})"
            ordered = sorted(
                discovered.values(),
                key=lambda x: (str(x.get("release_date") or ""), str(x.get("code") or "")),
                reverse=True,
            )[:max_items]
            for idx, meta in enumerate(ordered, start=1):
                code = str(meta.get("code") or "").strip()
                if not code:
                    continue
                if self.logger:
                    self.logger.info(f"抓取 {idx}/{len(ordered)}：{code}")
                sr = self._run_search(
                    code, sources=["javbus", "javdb"], search_kind="code",
                    match="exact", sort="relevance", result_limit=5, fetch_magnets=True,
                )
                res_list = sr.get("results") or [meta]
                er = build_enrich_result("javbus", code, res_list, query_note=note, ranking_item=meta)
                if not er.metadata.actors:
                    er.metadata.actors = [actor_name]
                out.append(er)
                time.sleep(delay)

        return out
