"""最佳磁力查詢、下載送出（115lite MCP / aria2 RPC）與進度查詢服務。

完整承接原 jav_pilot_db.py 的 --magnet / --download / --status 功能，
直接查詢 mv.db 的 v_best_magnets 視圖（額外顯示 has_nas_stock 避免重複下載）。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from typing import TYPE_CHECKING
import urllib.request

from eva.core.db import connect_db
from eva.core.normalizer import extract_dn, normalize_code

if TYPE_CHECKING:
    from eva.core.logger import EvaLogger
    from eva.core.settings import EvaSettings

TZ_UTC8 = timezone(timedelta(hours=8))


def parse_target_spec(spec: str) -> tuple[str, str, int | None]:
    raw = str(spec or "").strip()
    if ":" not in raw:
        raise ValueError('格式錯誤，請使用 "id:<番號>" 或 "actors:<演員>[:<上限>]"。')
    prefix, value = raw.split(":", 1)
    kind = prefix.strip().lower()
    val = value.strip()
    if kind in ("id", "code"):
        if not val:
            raise ValueError("id 番號不可為空。")
        return "id", normalize_code(val), None
    if kind in ("actors", "actor"):
        if ":" in val:
            name_part, limit_part = val.rsplit(":", 1)
            actor_name = name_part.strip()
            lim_str = limit_part.strip()
            if not actor_name or not lim_str.isdigit() or int(lim_str) < 1:
                raise ValueError(f"actors 格式錯誤：{val!r}")
            return "actors", actor_name, min(999, int(lim_str))
        if not val:
            raise ValueError("actors 演員名稱不可為空。")
        return "actors", val, 100
    raise ValueError(f'不支援的前綴 "{prefix}"，請使用 "id:" 或 "actors:"。')


def _format_bytes(size_bytes: int | float | str) -> str:
    try:
        n = float(size_bytes or 0)
    except (TypeError, ValueError):
        return "-"
    if n <= 0:
        return "0 B"
    if n >= 1024**4:
        return f"{n / (1024**4):.2f} TiB"
    if n >= 1024**3:
        return f"{n / (1024**3):.2f} GiB"
    if n >= 1024**2:
        return f"{n / (1024**2):.1f} MiB"
    if n >= 1024:
        return f"{n / 1024:.1f} KiB"
    return f"{int(n)} B"


def _format_speed(bps: int | float | str) -> str:
    try:
        n = float(bps or 0)
    except (TypeError, ValueError):
        return "0 B/s"
    if n <= 0:
        return "0 B/s"
    if n >= 1024**2:
        return f"{n / (1024**2):.2f} MiB/s"
    if n >= 1024:
        return f"{n / 1024:.1f} KiB/s"
    return f"{int(n)} B/s"


def _format_epoch(epoch: object) -> str:
    if epoch in (None, "", 0, "0"):
        return "-"
    try:
        return datetime.fromtimestamp(float(epoch), tz=TZ_UTC8).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return str(epoch)


def _parse_mcp_response(raw: str) -> dict:
    txt = raw.strip()
    if txt.startswith("{"):
        return json.loads(txt)
    last_obj: dict | None = None
    for line in txt.splitlines():
        s = line.strip()
        if s.startswith("data:"):
            payload = s[5:].strip()
            if payload.startswith("{"):
                last_obj = json.loads(payload)
    if last_obj is not None:
        return last_obj
    return {"error": {"message": f"無法解析 MCP 回應（長度 {len(txt)}）"}}


def _extract_list(payload: object, keys: tuple[str, ...], depth: int = 0) -> list[dict]:
    if depth > 4:
        return []
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict):
        for k in keys:
            v = payload.get(k)
            if isinstance(v, list):
                return [x for x in v if isinstance(x, dict)]
        if payload.get("data") is not None:
            return _extract_list(payload["data"], keys, depth + 1)
    return []


def _query_best_rows(conn: sqlite3.Connection, spec: str) -> tuple[str, str, list[sqlite3.Row]]:
    kind, val, spec_limit = parse_target_spec(spec)
    if kind == "id":
        rows = conn.execute(
            "SELECT * FROM v_best_magnets WHERE UPPER(code) = ? ORDER BY code ASC",
            (val,),
        ).fetchall()
        return kind, f"番號：{val}", rows
    max_items = spec_limit if spec_limit is not None else 100
    rows = conn.execute(
        """
        SELECT DISTINCT vb.*, m.first_seen_at AS db_entered_at
        FROM v_best_magnets vb
        JOIN video_actors va ON va.video_id = vb.video_id
        JOIN actors a ON a.actor_id = va.actor_id
        LEFT JOIN magnets m ON m.info_hash = vb.info_hash
        WHERE a.canonical_name LIKE ?
        ORDER BY COALESCE(m.first_seen_at, '') DESC, COALESCE(vb.release_date, '') DESC, vb.code ASC
        LIMIT ?
        """,
        (f"%{val}%", max_items),
    ).fetchall()
    return kind, f"演員關鍵字：{val}（最多 {max_items} 筆）", rows


def query_best_magnets(settings: EvaSettings, logger: EvaLogger, spec: str) -> int:
    """從 mv.db 查詢最佳磁力（並標示 NAS 在庫狀態）。"""
    conn = connect_db(settings.db_path, busy_timeout_ms=settings.busy_timeout_ms, read_only=True)
    try:
        _, label, rows = _query_best_rows(conn, spec)
    finally:
        conn.close()

    if not rows:
        logger.info(f"找不到符合條件的影片（{label}）")
        return 0

    lines: list[str] = []
    for idx, r in enumerate(rows, start=1):
        stock = "在庫" if r["has_nas_stock"] else "無庫存"
        lines.append(
            f"{idx}. [{r['code']}] 庫存={stock}｜發行={r['release_date'] or '-'}｜來源={r['sources'] or '-'}｜演員={r['actors'] or '-'}"
        )
        lines.append(f"   標題：{r['title'] or '-'}")
        if r["magnet_uri"]:
            lines.append(
                f"   BestChoice：{r['size_text']}｜4K={r['is_4k']}｜LTX={r['is_ltx']}｜Uncensored={r['is_uncensored']}｜中字={r['has_ch_sub']}"
            )
            lines.append(f"   磁力：{r['magnet_uri']}")
        else:
            lines.append("   BestChoice：（目前無可用磁力連結）")
    logger.summary(f"最佳磁力查詢（{label}，共 {len(rows)} 部）", lines)
    return 0


def _submit_aria2(items: list[sqlite3.Row], settings: EvaSettings, logger: EvaLogger) -> tuple[int, int]:
    if not settings.aria2_rpc_secret:
        logger.error("未設定 ARIA2_RPC_SECRET（請確認 DL_ENV_PATH 或 .env）。")
        return 0, len(items)
    ok_cnt = fail_cnt = 0
    for idx, r in enumerate(items, start=1):
        code = str(r["code"])
        body = json.dumps({
            "jsonrpc": "2.0",
            "id": f"eva-{idx}",
            "method": "aria2.addUri",
            "params": [f"token:{settings.aria2_rpc_secret}", [r["magnet_uri"]], {"dir": settings.aria2_download_dir}],
        }).encode("utf-8")
        req = urllib.request.Request(
            settings.aria2_rpc_url, data=body, headers={"Content-Type": "application/json"}, method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            if "result" in data:
                logger.ok(f"已送出至 aria2：{code}（gid={data['result']}）")
                ok_cnt += 1
            else:
                logger.error(f"送出至 aria2 失敗：{code}（{data.get('error')}）")
                fail_cnt += 1
        except Exception as exc:
            logger.error(f"送出至 aria2 失敗：{code}（{type(exc).__name__}: {exc}）")
            fail_cnt += 1
    return ok_cnt, fail_cnt


def _mcp_session_post(mcp_url: str, auth_header: str, payload: dict, sid: str | None = None) -> tuple[str | None, str]:
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "Authorization": auth_header,
    }
    if sid:
        headers["Mcp-Session-Id"] = sid
    req = urllib.request.Request(
        mcp_url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST"
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        new_sid = resp.headers.get("Mcp-Session-Id") or resp.headers.get("mcp-session-id")
        return new_sid, resp.read().decode("utf-8", errors="replace")


def _submit_115lite(items: list[sqlite3.Row], settings: EvaSettings, logger: EvaLogger, batch_size: int = 10) -> tuple[int, int]:
    if not settings.lite115_auth_header:
        logger.error("未找到 115-lite-web 認證資訊（請設定 LITE115_AUTH_HEADER 或確認 MCP_CONFIG_PATH）。")
        return 0, len(items)
    try:
        sid, init_raw = _mcp_session_post(
            settings.lite115_mcp_url,
            settings.lite115_auth_header,
            {
                "jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "eva", "version": "2.0"}},
            },
        )
        init_res = _parse_mcp_response(init_raw)
        if "error" in init_res:
            logger.error(f"115lite MCP initialize 失敗：{init_res['error']}")
            return 0, len(items)
        if sid:
            try:
                _mcp_session_post(settings.lite115_mcp_url, settings.lite115_auth_header, {"jsonrpc": "2.0", "method": "notifications/initialized"}, sid=sid)
            except Exception:
                pass
    except Exception as exc:
        logger.error(f"無法連線 115lite MCP：{type(exc).__name__}: {exc}")
        return 0, len(items)

    ok_cnt = fail_cnt = 0
    req_id = 2
    for start in range(0, len(items), batch_size):
        chunk = items[start:start + batch_size]
        codes = [str(r["code"]) for r in chunk]
        urls = [str(r["magnet_uri"]) for r in chunk]
        try:
            _, raw = _mcp_session_post(
                settings.lite115_mcp_url,
                settings.lite115_auth_header,
                {
                    "jsonrpc": "2.0", "id": req_id, "method": "tools/call",
                    "params": {"name": "add_offline_download", "arguments": {"urls": urls, "save_dir_id": settings.lite115_save_dir_id}},
                },
                sid=sid,
            )
            req_id += 1
            res = _parse_mcp_response(raw)
            tool_res = res.get("result") or {}
            if res.get("error") or tool_res.get("isError"):
                logger.error(f"送出至 115lite 失敗：{', '.join(codes)}")
                fail_cnt += len(chunk)
            else:
                logger.ok(f"已送出至 115lite：{', '.join(codes)}（save_dir_id={settings.lite115_save_dir_id}）")
                ok_cnt += len(chunk)
        except Exception as exc:
            logger.error(f"送出至 115lite 失敗：{', '.join(codes)}（{type(exc).__name__}: {exc}）")
            fail_cnt += len(chunk)
    return ok_cnt, fail_cnt


def submit_single_magnet(
    settings: EvaSettings,
    *,
    tool: str,
    magnet_uri: str,
    code: str = "",
) -> dict[str, object]:
    """透過 Aria2 JSON-RPC 或 115lite MCP 送出單筆磁力下載任務（供 Web API 共用，絕不洩漏憑證）。"""
    clean_tool = str(tool or "").strip().lower()
    if clean_tool not in ("aria2", "115lite"):
        raise ValueError(f"不支援的下載方式：{tool}（僅支援 aria2 或 115lite）")
    uri = str(magnet_uri or "").strip()
    if not uri.lower().startswith("magnet:?"):
        raise ValueError("無效的磁力連結格式（必須以 magnet:? 開頭）")
    label = str(code or "").strip() or "未命名作品"

    if clean_tool == "aria2":
        if not settings.aria2_rpc_url or not settings.aria2_rpc_secret:
            raise RuntimeError("尚未設定 Aria2 RPC 連線位址或金鑰（請確認 ARIA2_RPC_URL / ARIA2_RPC_SECRET）")
        body = json.dumps(
            {
                "jsonrpc": "2.0",
                "id": "eva-web",
                "method": "aria2.addUri",
                "params": [
                    f"token:{settings.aria2_rpc_secret}",
                    [uri],
                    {"dir": settings.aria2_download_dir},
                ],
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            settings.aria2_rpc_url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
        except Exception as exc:
            raise RuntimeError(f"無法連線 Aria2 RPC：{type(exc).__name__}") from exc
        if "result" not in data:
            err_msg = (data.get("error") or {}).get("message") if isinstance(data.get("error"), dict) else "RPC 回應錯誤"
            raise RuntimeError(f"Aria2 下載建立失敗：{err_msg}")
        gid = str(data["result"])
        return {
            "ok": True,
            "tool": "aria2",
            "gid": gid,
            "message": f"已送出 {label} 至 Aria2 下載（GID: {gid}）",
        }

    if not settings.lite115_mcp_url or not settings.lite115_auth_header:
        raise RuntimeError("尚未設定 115lite MCP 位址或認證資訊（請確認 LITE115_MCP_URL / LITE115_AUTH_HEADER）")
    try:
        sid, init_raw = _mcp_session_post(
            settings.lite115_mcp_url,
            settings.lite115_auth_header,
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "eva-web", "version": "2.0"},
                },
            },
        )
        init_res = _parse_mcp_response(init_raw)
        if "error" in init_res:
            raise RuntimeError("115lite MCP 初始化失敗")
        if sid:
            try:
                _mcp_session_post(
                    settings.lite115_mcp_url,
                    settings.lite115_auth_header,
                    {"jsonrpc": "2.0", "method": "notifications/initialized"},
                    sid=sid,
                )
            except Exception:
                pass
        _, raw = _mcp_session_post(
            settings.lite115_mcp_url,
            settings.lite115_auth_header,
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "add_offline_download",
                    "arguments": {"urls": [uri], "save_dir_id": settings.lite115_save_dir_id},
                },
            },
            sid=sid,
        )
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f"無法連線 115lite MCP：{type(exc).__name__}") from exc

    res = _parse_mcp_response(raw)
    tool_res = res.get("result") or {}
    if res.get("error") or tool_res.get("isError"):
        raise RuntimeError("115lite 離線下載建立失敗")
    return {
        "ok": True,
        "tool": "115lite",
        "save_dir_id": settings.lite115_save_dir_id,
        "message": f"已送出 {label} 至 115lite 離線下載（目錄 ID: {settings.lite115_save_dir_id}）",
    }


def run_download(settings: EvaSettings, logger: EvaLogger, spec: str, dltool: str, dry_run: bool) -> int:
    conn = connect_db(settings.db_path, busy_timeout_ms=settings.busy_timeout_ms, read_only=True)
    try:
        _, label, rows = _query_best_rows(conn, spec)
    finally:
        conn.close()

    if not rows:
        logger.warning(f"資料庫找不到符合條件的影片（{label}）")
        return 1

    with_mag = [r for r in rows if r["magnet_uri"]]
    skipped = [r for r in rows if not r["magnet_uri"]]
    dest = f"save_dir_id={settings.lite115_save_dir_id}" if dltool == "115lite" else f"dir={settings.aria2_download_dir}"
    lines = [
        f"條件：{label}｜工具：{dltool}｜目標：{dest}",
        f"符合影片：{len(rows)}｜有 BestChoice 磁力：{len(with_mag)}｜略過（無磁力）：{len(skipped)}",
    ]
    for idx, r in enumerate(with_mag, start=1):
        stock = "NAS在庫" if r["has_nas_stock"] else "無庫存"
        lines.append(
            f"{idx}. [{r['code']}] ({stock}) {r['size_text']}｜4K={r['is_4k']}｜LTX={r['is_ltx']}｜中字={r['has_ch_sub']}"
        )
        lines.append(f"   磁力：{r['magnet_uri']}")
    logger.summary(f"下載任務清單{' [DRY-RUN]' if dry_run else ''}", lines)

    if not with_mag:
        return 1
    if dry_run:
        cred_state = "SET" if (settings.aria2_rpc_secret if dltool == "aria2" else settings.lite115_auth_header) else "UNSET"
        logger.info(f"[DRY-RUN] 預計送出 {len(with_mag)} 筆至 {dltool}（憑證狀態={cred_state}）")
        return 0

    ok_cnt, fail_cnt = (
        _submit_aria2(with_mag, settings, logger)
        if dltool == "aria2"
        else _submit_115lite(with_mag, settings, logger)
    )
    logger.summary("下載送出結果", [f"工具：{dltool}｜成功：{ok_cnt}｜失敗：{fail_cnt}"])
    return 0 if fail_cnt == 0 else 1


def _aria2_call(settings: EvaSettings, method: str, extra: list | None = None) -> object:
    body = json.dumps({
        "jsonrpc": "2.0", "id": "eva-st", "method": method,
        "params": [f"token:{settings.aria2_rpc_secret}"] + (extra or []),
    }).encode("utf-8")
    req = urllib.request.Request(
        settings.aria2_rpc_url, data=body, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    if "error" in data:
        raise RuntimeError(str(data["error"]))
    return data.get("result")


def run_status(settings: EvaSettings, logger: EvaLogger, dltool: str) -> int:
    if dltool == "aria2":
        if not settings.aria2_rpc_secret:
            logger.error("未設定 ARIA2_RPC_SECRET。")
            return 1
        try:
            gstat = _aria2_call(settings, "aria2.getGlobalStat") or {}
            active = _aria2_call(settings, "aria2.tellActive") or []
            waiting = _aria2_call(settings, "aria2.tellWaiting", [0, 50]) or []
            stopped = _aria2_call(settings, "aria2.tellStopped", [0, 50]) or []
        except Exception as exc:
            logger.error(f"查詢 aria2 狀態失敗：{type(exc).__name__}: {exc}")
            return 1
        lines = [
            f"RPC：{settings.aria2_rpc_url}",
            f"下載速率：{_format_speed(gstat.get('downloadSpeed', 0))}｜進行中：{gstat.get('numActive', len(active))}｜等待：{gstat.get('numWaiting', len(waiting))}｜已停止：{gstat.get('numStopped', len(stopped))}",
        ]
        for t in list(active) + list(waiting) + list(stopped)[:10]:
            total = int(t.get("totalLength") or 0)
            done = int(t.get("completedLength") or 0)
            pct = f"{(done * 100.0 / total):.1f}%" if total > 0 else "-"
            bt_name = ((t.get("bittorrent") or {}).get("info") or {}).get("name") or t.get("gid", "-")
            lines.append(f"[{t.get('status')}] {bt_name}｜{_format_bytes(total or done)}｜{pct}｜{_format_speed(t.get('downloadSpeed', 0))}")
        logger.summary("aria2 下載進度", lines)
        return 0

    if not settings.lite115_auth_header:
        logger.error("未找到 115-lite-web 認證資訊。")
        return 1
    try:
        sid, init_raw = _mcp_session_post(
            settings.lite115_mcp_url,
            settings.lite115_auth_header,
            {
                "jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "eva", "version": "2.0"}},
            },
        )
        init_res = _parse_mcp_response(init_raw)
        if "error" in init_res:
            raise RuntimeError(str(init_res["error"]))
        if sid:
            try:
                _mcp_session_post(settings.lite115_mcp_url, settings.lite115_auth_header, {"jsonrpc": "2.0", "method": "notifications/initialized"}, sid=sid)
            except Exception:
                pass

        def call_tool(req_id: int, name: str, args: dict | None = None) -> object:
            _, raw = _mcp_session_post(
                settings.lite115_mcp_url,
                settings.lite115_auth_header,
                {"jsonrpc": "2.0", "id": req_id, "method": "tools/call", "params": {"name": name, "arguments": args or {}}},
                sid=sid,
            )
            res = _parse_mcp_response(raw)
            content = (res.get("result") or {}).get("content") or []
            if content and isinstance(content[0], dict):
                txt = str(content[0].get("text") or "").strip()
                if txt.startswith(("{", "[")):
                    try:
                        return json.loads(txt)
                    except json.JSONDecodeError:
                        return txt
                return txt
            return {}

        quota = call_tool(2, "get_offline_quota")
        quota_str = str(quota)[:160]
        if isinstance(quota, dict):
            d = quota.get("data") if isinstance(quota.get("data"), dict) else quota
            parts = [f"{k}={d[k]}" for k in ("surplus", "left", "remaining", "used", "total", "limit") if k in d]
            if parts:
                quota_str = "、".join(parts)
        tasks = _extract_list(call_tool(3, "get_offline_tasks", {"page": 1}), ("tasks", "items", "list", "results"))
    except Exception as exc:
        logger.error(f"查詢 115lite 狀態失敗：{type(exc).__name__}: {exc}")
        return 1

    lines = [f"離線配額：{quota_str}", f"第 1 頁任務數：{len(tasks)}"]
    for idx, t in enumerate(tasks[:20], start=1):
        pct = t.get("display_percent") if "display_percent" in t else (t.get("percentDone") or t.get("percent") or 0)
        lines.append(
            f"{idx}. [{t.get('status_text') or t.get('display_status') or t.get('status')}] {t.get('name', '-')}｜{_format_bytes(t.get('size', 0))}｜{pct}%｜{_format_epoch(t.get('add_time'))}"
        )
    logger.summary("115lite 離線下載進度", lines)
    return 0
