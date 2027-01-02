"""純 .env 組態載入器（不使用 config.yaml 或其他設定檔）。

搜尋順序：
1. 明確傳入的 env_file（--env-file）
2. 專案根目錄下的 .env（正式環境部署慣例）
3. /vol1/1000/Share/_env/Eva.dev.env（開發環境慣例）
4. 程序環境變數 os.environ

並支援透過 JAV_PILOT_ENV_PATH、DL_ENV_PATH、MCP_CONFIG_PATH 動態讀取單一真相來源憑證。
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from eva.core.logger import EvaLogger

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DEV_ENV_PATH = Path("/vol1/1000/Share/_env/Eva.dev.env")


def parse_env_file(path: Path) -> dict[str, str]:
    """安全解析 KEY=VALUE 格式的 .env 檔（不執行任何 shell 指令）。"""
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("export "):
            s = s[7:].strip()
        if "=" not in s:
            continue
        key, val = s.split("=", 1)
        key = key.strip()
        val = val.strip()
        if not key:
            continue
        if val and val[0] in ('"', "'"):
            quote = val[0]
            chars: list[str] = []
            i = 1
            while i < len(val):
                ch = val[i]
                if ch == "\\" and quote == '"' and i + 1 < len(val):
                    chars.append(val[i + 1])
                    i += 2
                    continue
                if ch == quote:
                    break
                chars.append(ch)
                i += 1
            out[key] = "".join(chars)
        else:
            hash_idx = val.find(" #")
            if hash_idx != -1:
                val = val[:hash_idx].rstrip()
            out[key] = val
    return out


def _parse_bool(val: str, default: bool = False) -> bool:
    s = str(val or "").strip().lower()
    if s in ("1", "true", "yes", "on"):
        return True
    if s in ("0", "false", "no", "off"):
        return False
    return default


@dataclass(frozen=True)
class ExtraRootConfig:
    root_code: str
    display_name: str
    nas_linux_path: Path
    smb_unc_path: str | None = None
    macos_smb_path: str | None = None
    pool_group: str = "nas_cachedev4"
    code_prefix: str = ""
    alpha_only: bool = False


@dataclass
class EvaSettings:
    env_file: Path | None
    db_path: Path
    backup_dir: Path
    avs_root: Path
    avs_smb_unc: str
    avs_macos_smb: str
    cover_dir: Path
    thumb_cache_dir: Path
    dedup_quarantine_dir: Path
    scan_alpha_only: bool
    busy_timeout_ms: int

    jav_pilot_base_url: str
    jav_pilot_env_path: Path | None
    jav_pilot_username: str
    jav_pilot_password: str

    dl_env_path: Path | None
    mcp_config_path: Path | None
    aria2_rpc_url: str
    aria2_rpc_secret: str
    aria2_download_dir: str
    lite115_mcp_url: str
    lite115_auth_header: str
    lite115_save_dir_id: str

    enrich_sources: list[str] = field(default_factory=lambda: ["jav_pilot", "javbus"])
    request_delay_sec: float = 0.5
    http_timeout_sec: int = 25
    http_proxy: str = ""
    readonly: bool = False
    extra_roots: list[ExtraRootConfig] = field(default_factory=list)
    inbox_dir: Path = field(default_factory=lambda: Path("/vol1/1000/Aria2"))
    inbox_display_path: str = ""
    stream_log_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "logs")
    hls_tmp_dir: Path = field(default_factory=lambda: Path("/tmp/eva_hls"))
    max_transcode_sessions: int = 2
    ffmpeg_hwaccel: str = "auto"
    auto_translate_series: bool = True

    def register_secrets(self, logger: EvaLogger) -> None:
        """將所有敏感憑證註冊至日誌遮罩清單，防止意外輸出。"""
        logger.register_secret(self.jav_pilot_password)
        logger.register_secret(self.aria2_rpc_secret)
        logger.register_secret(self.lite115_auth_header)


def discover_env_file(explicit: str | Path | None = None) -> Path | None:
    if explicit is not None:
        p = Path(explicit).expanduser()
        if not p.is_file():
            raise FileNotFoundError(f"找不到指定的 .env 檔：{p}")
        return p
    prd_env = PROJECT_ROOT / ".env"
    if prd_env.is_file():
        return prd_env
    if DEFAULT_DEV_ENV_PATH.is_file():
        return DEFAULT_DEV_ENV_PATH
    return None


def load_settings(env_file: str | Path | None = None) -> EvaSettings:
    """載入並整合 .env 與外部單一真相來源憑證檔。"""
    resolved_env_file = discover_env_file(env_file)
    base_env = parse_env_file(resolved_env_file) if resolved_env_file else {}

    def get(key: str, default: str = "") -> str:
        ev = os.environ.get(key)
        if ev is not None and ev.strip() != "":
            return ev.strip()
        fv = base_env.get(key)
        if fv is not None and fv.strip() != "":
            return fv.strip()
        return default

    # 動態讀取 JAV-Pilot .env（單一真相來源）
    jp_env_raw = get("JAV_PILOT_ENV_PATH", "")
    jp_env_path = Path(jp_env_raw).expanduser() if jp_env_raw else None
    jp_ext = parse_env_file(jp_env_path) if (jp_env_path and jp_env_path.is_file()) else {}

    def get_jp(key: str, default: str = "") -> str:
        direct = get(key, "")
        if direct:
            return direct
        return jp_ext.get(key, default).strip()

    # 動態讀取下載器 .env 與 MCP 設定檔
    dl_env_raw = get("DL_ENV_PATH", "")
    dl_env_path = Path(dl_env_raw).expanduser() if dl_env_raw else None
    dl_ext = parse_env_file(dl_env_path) if (dl_env_path and dl_env_path.is_file()) else {}

    def get_dl(key: str, default: str = "") -> str:
        direct = get(key, "")
        if direct:
            return direct
        return dl_ext.get(key, default).strip()

    mcp_raw = get("MCP_CONFIG_PATH", "")
    mcp_path = Path(mcp_raw).expanduser() if mcp_raw else None
    mcp_url = get_dl("LITE115_MCP_URL", "")
    mcp_auth = get_dl("LITE115_AUTH_HEADER", "")
    if (not mcp_url or not mcp_auth) and mcp_path and mcp_path.is_file():
        try:
            mcp_cfg = json.loads(mcp_path.read_text(encoding="utf-8"))
            srv = (mcp_cfg.get("mcpServers") or {}).get("115-lite-web") or {}
            if not mcp_url and srv.get("serverUrl"):
                mcp_url = str(srv["serverUrl"]).strip()
            headers = srv.get("headers") or {}
            if not mcp_auth and headers.get("Authorization"):
                mcp_auth = str(headers["Authorization"]).strip()
        except Exception:
            pass

    enrich_raw = get("EVA_ENRICH_SOURCES", "jav_pilot,javbus")
    enrich_sources = [s.strip().lower() for s in enrich_raw.split(",") if s.strip()]

    proxy = get("EVA_HTTP_PROXY", "") or jp_ext.get("JAV_PILOT_PROXY", "").strip()

    extra_roots_raw = get("EVA_EXTRA_ROOTS", "")
    extra_roots: list[ExtraRootConfig] = []
    for raw_code in extra_roots_raw.split(","):
        rc = raw_code.strip().upper()
        if not rc:
            continue
        r_path = get(f"EVA_ROOT_{rc}_PATH", "")
        if not r_path:
            continue
        extra_roots.append(
            ExtraRootConfig(
                root_code=rc,
                display_name=get(f"EVA_ROOT_{rc}_NAME", rc),
                nas_linux_path=Path(r_path).expanduser(),
                smb_unc_path=get(f"EVA_ROOT_{rc}_SMB_UNC", "") or None,
                macos_smb_path=get(f"EVA_ROOT_{rc}_MACOS_SMB", "") or None,
                pool_group=get(f"EVA_ROOT_{rc}_POOL_GROUP", "nas_cachedev4"),
                code_prefix=get(f"EVA_ROOT_{rc}_PREFIX", "").upper(),
                alpha_only=_parse_bool(get(f"EVA_ROOT_{rc}_ALPHA_ONLY", "false"), default=False),
            )
        )

    return EvaSettings(
        env_file=resolved_env_file,
        db_path=Path(get("EVA_DB_PATH", str(PROJECT_ROOT / "data" / "mv.db"))).expanduser(),
        backup_dir=Path(get("EVA_BACKUP_DIR", str(PROJECT_ROOT / "backups"))).expanduser(),
        avs_root=Path(get("EVA_AVS_ROOT", "/vol02/1000-0-85ffee02/AVS")).expanduser(),
        avs_smb_unc=get("EVA_AVS_SMB_UNC", r"\\spa\JCD\AVS"),
        avs_macos_smb=get("EVA_AVS_MACOS_SMB", "smb://spa/JCD/AVS"),
        cover_dir=Path(get("EVA_COVER_DIR", "/vol1/1000/Share/AVS")).expanduser(),
        thumb_cache_dir=Path(get("EVA_THUMB_CACHE_DIR", "/vol1/1000/Share/AVS/.thumbs")).expanduser(),
        dedup_quarantine_dir=Path(
            get("EVA_DEDUP_QUARANTINE_DIR", "/vol02/1000-0-85ffee02/AVS/.eva_dedup_quarantine")
        ).expanduser(),
        scan_alpha_only=_parse_bool(get("EVA_SCAN_ALPHA_ONLY", "true"), default=True),
        busy_timeout_ms=int(get("EVA_DB_BUSY_TIMEOUT_MS", "10000")),
        jav_pilot_base_url=get("JAV_PILOT_BASE_URL", "http://192.168.11.90:8766").rstrip("/"),
        jav_pilot_env_path=jp_env_path,
        jav_pilot_username=get_jp("JAV_PILOT_AUTH_USERNAME", ""),
        jav_pilot_password=get_jp("JAV_PILOT_AUTH_PASSWORD", ""),
        dl_env_path=dl_env_path,
        mcp_config_path=mcp_path,
        aria2_rpc_url=get_dl("ARIA2_RPC_URL", "http://127.0.0.1:6800/jsonrpc"),
        aria2_rpc_secret=get_dl("ARIA2_RPC_SECRET", ""),
        aria2_download_dir=get_dl("ARIA2_DOWNLOAD_DIR", "/downloads"),
        lite115_mcp_url=mcp_url or "http://192.168.11.90:11510/mcp-server",
        lite115_auth_header=mcp_auth,
        lite115_save_dir_id=get_dl("LITE115_SAVE_DIR_ID", "0"),
        enrich_sources=enrich_sources,
        request_delay_sec=float(get("EVA_REQUEST_DELAY_SEC", "0.5")),
        http_timeout_sec=int(get("EVA_HTTP_TIMEOUT_SEC", "25")),
        http_proxy=proxy,
        readonly=_parse_bool(get("EVA_READONLY", "false"), default=False),
        extra_roots=extra_roots,
        inbox_dir=Path(get("EVA_INBOX_DIR", "/vol1/1000/Aria2")).expanduser(),
        inbox_display_path=get("EVA_HOST_INBOX_DIR", ""),
        stream_log_dir=Path(get("EVA_STREAM_LOG_DIR", str(PROJECT_ROOT / "logs"))).expanduser(),
        hls_tmp_dir=Path(get("EVA_HLS_TMP_DIR", "/tmp/eva_hls")).expanduser(),
        max_transcode_sessions=max(1, int(get("EVA_MAX_TRANSCODE_SESSIONS", "2"))),
        ffmpeg_hwaccel=get("EVA_FFMPEG_HWACCEL", "auto").strip().lower() or "auto",
        auto_translate_series=_parse_bool(get("EVA_AUTO_TRANSLATE_SERIES", "true"), default=True),
    )
