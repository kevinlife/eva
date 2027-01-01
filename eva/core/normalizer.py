"""番號正規化、別名壓縮、檔名特徵抽取（含 _C / _LTX / 多分段）與品質評分規則。

領域規則（專案 AGENTS.md）：
- 檔名含 _C（不分大小寫）通常代表中文字幕（is_ch_sub = 1）。
- 檔名含 _LTX（不分大小寫）代表清晰的無碼（流出），評分權重高於一般無碼。
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import PurePosixPath
import re
import unicodedata
import urllib.parse

VIDEO_EXTS = {
    ".mp4", ".mkv", ".avi", ".wmv", ".rmvb", ".mpg", ".mpeg",
    ".m4v", ".mov", ".ts", ".flv", ".iso", ".vob", ".webm",
    ".divx", ".asf", ".ogm", ".m2ts", ".f4v",
}
COVER_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
SUBTITLE_EXTS = {".srt", ".ass", ".ssa", ".vtt", ".sub", ".idx"}
HTML_EXTS = {".html", ".htm"}
TXT_EXTS = {".txt"}
NFO_EXTS = {".nfo"}

_AD_PREFIX_RE = re.compile(
    r"^(?:\[[^\]]+\]\s*)*"
    r"(?:[a-z0-9.-]+\.(?:com|net|org|tv|cc|me|xyz|club|info)[@_ -]+)+",
    re.IGNORECASE,
)

# 不使用 \b，因 '_' 屬於 regex word char，會導致 VOD-041_[4K] 判斷失效
_EXTRACT_PATTERNS = [
    re.compile(r"(?<![A-Za-z0-9])(FC2[-_ ]?PPV[-_ ]?\d{5,8})(?![0-9])", re.IGNORECASE),
    re.compile(r"(?<![A-Za-z0-9])(FC2[-_ ]?\d{5,8})(?![0-9])", re.IGNORECASE),
    re.compile(r"(?<![A-Za-z0-9])(S-CUTE[-_ ]?\d{2,5})(?![0-9])", re.IGNORECASE),
    re.compile(r"(?<![A-Za-z0-9])(T28[-_ ]?\d{2,5})(?![0-9])", re.IGNORECASE),
    re.compile(r"(?<![A-Za-z0-9])(\d{3}[A-Z]{2,6}[-_]\d{2,5})(?![0-9])", re.IGNORECASE),
    re.compile(r"(?<![A-Za-z0-9])([A-Z]{2,6}[-_]\d{2,5})(?![0-9])", re.IGNORECASE),
]

_FC2_PPV_NORM_RE = re.compile(r"^FC2-?PPV-?(\d{5,8})$")

_WRAPPER_PREFIX_RE = re.compile(r"^(?:R-|K9|TKT|[34579])([A-Z]{2,6}-\d{2,5}[A-Z]?)$")
_STD_ALPHA_NUM_RE = re.compile(r"^([A-Z]{2,8})-(\d+)([A-Z]?)$")
_COMPACT_SPLIT_RE = re.compile(r"^([A-Z0-9]*?[A-Z])0*(\d+)([A-Z]*)$")

_BTIH_RE = re.compile(r"xt=urn:btih:([0-9a-fA-F]{32,40})", re.I)
_VIDEO_EXT_STRIP_RE = re.compile(
    r"\.(mp4|mkv|avi|wmv|ts|mov|iso|rmvb|flv|webm|mpg|mpeg|m4v|divx|vob|asf)$", re.I
)
_ACTOR_SPLIT_RE = re.compile(r"[、，]+")

_EXT_QUALITY_SCORE = {
    ".mkv": 60,
    ".mp4": 55,
    ".iso": 50,
    ".m2ts": 50,
    ".ts": 45,
    ".m4v": 45,
    ".mov": 40,
    ".wmv": 35,
    ".avi": 30,
    ".divx": 28,
    ".mpg": 25,
    ".mpeg": 25,
    ".vob": 25,
    ".flv": 20,
    ".rmvb": 15,
    ".webm": 30,
}


@dataclass(frozen=True)
class FilenameSignals:
    asset_type: str
    is_4k: int
    is_ch_sub: int
    is_uncensored: int
    is_ltx: int
    part_label: str | None


def normalize_code(raw_code: str) -> str:
    """將原始番號正規化為 Project Eva 大寫標準格式。"""
    code = unicodedata.normalize("NFKC", raw_code or "").strip().upper()
    if not code:
        return ""
    code = re.sub(r"[\s_]+", "-", code)
    code = re.sub(r"-{2,}", "-", code).strip("-")

    m_fc2 = _FC2_PPV_NORM_RE.match(code)
    if m_fc2:
        return f"FC2-PPV-{m_fc2.group(1)}"

    m_wrap = _WRAPPER_PREFIX_RE.match(code)
    if m_wrap:
        code = m_wrap.group(1)

    m_std = _STD_ALPHA_NUM_RE.match(code)
    if m_std:
        prefix, num, suffix = m_std.groups()
        if len(num) < 3:
            num = num.zfill(3)
        return f"{prefix}-{num}{suffix}"
    return code


def compact_alias_key(code: str) -> str:
    """產生忽略連字號、空白與前導零的壓縮檢索鍵（如 ABP-041 -> ABP41）。"""
    cleaned = re.sub(r"[^A-Z0-9]", "", unicodedata.normalize("NFKC", code or "").upper())
    if not cleaned:
        return ""
    m = _COMPACT_SPLIT_RE.match(cleaned)
    if m:
        return f"{m.group(1)}{m.group(2)}{m.group(3)}"
    return cleaned


def classify_asset_type(path_or_name: str) -> str:
    """依副檔名判斷資產類型。"""
    ext = PurePosixPath(path_or_name.replace("\\", "/")).suffix.lower()
    if ext in VIDEO_EXTS:
        return "video"
    if ext in COVER_EXTS:
        return "cover"
    if ext in SUBTITLE_EXTS:
        return "subtitle"
    if ext in HTML_EXTS:
        return "html"
    if ext in TXT_EXTS:
        return "txt"
    if ext in NFO_EXTS:
        return "nfo"
    return "other"


def strip_video_ext(text: str) -> str:
    return _VIDEO_EXT_STRIP_RE.sub("", str(text or "").strip())


def detect_4k(text: str) -> bool:
    return bool(re.search(r"(?:^|[^a-z0-9])(4k|2160p|uhd)(?:[^a-z0-9]|$)", str(text or ""), re.I))


def detect_ltx(text: str) -> bool:
    """偵測清晰無碼流出標記（_LTX / -LTX / LTX / leaked / leak）。"""
    return bool(re.search(r"(?:^|[^a-z0-9])(ltx|leaked|leak)(?:[^a-z0-9]|$)", str(text or ""), re.I))


def detect_chinese_sub(text: str) -> bool:
    """偵測中文字幕標記（含 _C / -C / ch / chi / chs / cht / 中字 / 中文字幕）。"""
    low = strip_video_ext(text).lower()
    if not low:
        return False
    if re.search(r"(中文字幕|中文|中字|字幕)", low):
        return True
    if re.search(r"(?:^|[-_.@\[\(\s])(?:ch|chi|chs|cht)(?:$|[-_.@\]\)\s])", low):
        return True
    if re.search(r"(?:\d|[-_.])ch(?:$|[-_.@\]\)\s])", low):
        return True
    if re.search(r"[-_]c(?:$|[-_.@\]\)\s])", low):
        return True
    return False


def detect_uncensored(text: str, is_ltx: bool = False) -> bool:
    """偵測無碼標記（_LTX 必同時為無碼）。"""
    if is_ltx:
        return True
    low = strip_video_ext(text).lower()
    if not low:
        return False
    if re.search(r"(uncensor|unleaked|無修正|无修正|無碼|无码|破解|流出)", low):
        return True
    if re.search(r"(?:\d|[-_.@\[\(\s])(?:ai|ltx|uc|unc)(?:$|[-_.@\]\)\s])", low):
        return True
    if re.search(r"[-_]u(?:$|[-_.@\]\)\s])", low):
        return True
    return False


def detect_part_label(stem: str) -> str | None:
    """從檔名（不含副檔名）偵測分段標記（cd1/part2/disc1/140794A/AVOP-404-A 等）。

    注意：單獨的 -C / _C 代表中文字幕，不直接視為 part C；
    若同資料夾同時存在 A/B 兄弟檔，由去重引擎另行判定為多段。
    """
    m_cd = re.search(r"(?:^|[-_.\s\d\]])(cd\d+|part\d+|disc\d+|pt\d+)(?:[-_.\s\[]|$)", stem, re.I)
    if m_cd:
        return m_cd.group(1).upper()

    # Arzon 分段：1077646A_C.mp4 / 140794A.wmv / 140794B.wmv
    m_arzon = re.match(r"^\d{5,8}([A-D])(?:_C)?$", stem, re.I)
    if m_arzon:
        return m_arzon.group(1).upper()

    # 番號後接 -A / -B / -D（避免將 -C 中字誤判為 C 段）
    m_dash_part = re.search(r"[A-Z]{2,6}-\d{2,5}[-_]([ABD])$", stem, re.I)
    if m_dash_part:
        return m_dash_part.group(1).upper()

    # 番號緊接 A / B / D（如 AVOP-408A / AVOP-408B）
    m_attached = re.search(r"[A-Z]{2,6}-\d{2,5}([ABD])$", stem, re.I)
    if m_attached:
        return m_attached.group(1).upper()

    return None


def parse_filename_signals(path_or_name: str, *, force_ch_sub: bool = False) -> FilenameSignals:
    """抽取檔案資產類型、4K、_C 中字、_LTX 清晰無碼、一般無碼與分段標記。"""
    norm = path_or_name.replace("\\", "/")
    p = PurePosixPath(norm)
    name = p.name
    stem = p.stem
    parent = p.parent.name if p.parent and p.parent.name else ""
    combined = f"{parent}/{name}"

    asset_type = classify_asset_type(name)
    is_4k = 1 if detect_4k(combined) else 0
    is_ltx = 1 if detect_ltx(combined) else 0
    is_uncensored = 1 if (is_ltx or detect_uncensored(combined, is_ltx=bool(is_ltx))) else 0
    is_ch_sub = 1 if (
        force_ch_sub
        or detect_chinese_sub(name)
        or bool(re.search(r"(?:中文字幕|中字|字幕)", combined))
        or bool(re.search(r"(?:[-_]c|ch)$", parent, re.I))
    ) else 0
    part_label = detect_part_label(stem)

    return FilenameSignals(
        asset_type=asset_type,
        is_4k=is_4k,
        is_ch_sub=is_ch_sub,
        is_uncensored=is_uncensored,
        is_ltx=is_ltx,
        part_label=part_label,
    )


def score_video_quality(filename: str, size_bytes: int, signals: FilenameSignals | None = None) -> tuple[int, int, int, int, int, int]:
    """回傳可排序之影片版本品質分數元組（越大越優先保留）。

    權重原則（專案 AGENTS.md）：
    1. _LTX（清晰無碼流出）高於一般無碼
    2. 4K / 2160p
    3. 一般無碼
    4. _C 中文字幕
    5. 容器格式品質（mkv/mp4/iso 優先於 avi/rmvb）
    6. 檔案大小（位元組）
    """
    sig = signals or parse_filename_signals(filename)
    ext = PurePosixPath(filename).suffix.lower()
    ext_score = _EXT_QUALITY_SCORE.get(ext, 10)
    return (
        sig.is_ltx,
        sig.is_4k,
        sig.is_uncensored,
        sig.is_ch_sub,
        ext_score,
        int(size_bytes or 0),
    )


def extract_code_from_filename(filename: str, folder_name: str = "") -> str | None:
    """從檔名或資料夾名抽取並正規化標準番號。"""
    candidates = [
        _AD_PREFIX_RE.sub("", PurePosixPath(filename).stem),
        folder_name,
    ]
    for text in candidates:
        if not text:
            continue
        norm_text = unicodedata.normalize("NFKC", text)
        for pat in _EXTRACT_PATTERNS:
            m = pat.search(norm_text)
            if m:
                return normalize_code(m.group(1))
    return None


def compute_coded_target_dir(canonical_code: str, *, numeric_bucket: str = "0") -> str:
    """計算有番號影片在 JCD_AVS 底下的標準相對資料夾路徑。"""
    code = normalize_code(canonical_code)
    if not code:
        raise ValueError("canonical_code 不可為空")
    if code.isdigit():
        return f"{numeric_bucket}/{code}"
    if code.startswith("S-CUTE-"):
        prefix = "S-CUTE"
    elif code.startswith("FC2-"):
        prefix = "FC2"
    elif "-" in code:
        prefix = code.split("-", 1)[0]
    else:
        prefix = code
    first = prefix[0]
    bucket = first if first.isalpha() else numeric_bucket
    return f"{bucket}/{prefix}/{code}"


def choose_non_duplicate_relpath(
    target_dir_rel: str,
    filename: str,
    existing_relpaths_lower: set[str],
) -> str:
    """在目標目錄中挑選不碰撞的相對路徑（碰撞時補 _001/_002）。"""
    base_dir = target_dir_rel.strip("/")
    p = PurePosixPath(filename)
    stem, suffix = p.stem, p.suffix

    candidate = f"{base_dir}/{filename}" if base_dir else filename
    if candidate.lower() not in existing_relpaths_lower:
        return candidate

    idx = 1
    while True:
        alt = f"{stem}_{idx:03d}{suffix}"
        candidate = f"{base_dir}/{alt}" if base_dir else alt
        if candidate.lower() not in existing_relpaths_lower:
            return candidate
        idx += 1


# ----------------------------------------------------------------------
# 磁力與演員解析輔助（整合自原 jav_pilot_db.py）
# ----------------------------------------------------------------------
def parse_size_bytes(size_str: str) -> int:
    m = re.search(r"([\d.]+)\s*(TiB|GiB|MiB|KiB|TB|GB|MB|KB|B)", str(size_str or ""), re.I)
    if not m:
        return 0
    val = float(m.group(1))
    unit = m.group(2).upper()
    mult = {
        "B": 1,
        "KB": 1024, "KIB": 1024,
        "MB": 1024**2, "MIB": 1024**2,
        "GB": 1024**3, "GIB": 1024**3,
        "TB": 1024**4, "TIB": 1024**4,
    }[unit]
    return int(val * mult)


def format_size(size_bytes: int | float) -> str:
    n = float(size_bytes or 0)
    if n <= 0:
        return "-"
    if n >= 1024**4:
        return f"{n / (1024**4):.2f} TB"
    if n >= 1024**3:
        return f"{n / (1024**3):.2f} GB"
    if n >= 1024**2:
        return f"{n / (1024**2):.1f} MB"
    if n >= 1024:
        return f"{n / 1024:.1f} KB"
    return f"{int(n)} B"


def extract_info_hash(uri: str, info_hash: str = "") -> str:
    ih = str(info_hash or "").strip().lower()
    if ih:
        return ih
    u = str(uri or "").strip()
    m = _BTIH_RE.search(u)
    if m:
        return m.group(1).lower()
    return hashlib.sha256(u.lower().encode("utf-8")).hexdigest()[:40]


def extract_dn(uri: str) -> str:
    try:
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(str(uri or "")).query)
        vals = qs.get("dn") or []
        return vals[0] if vals else ""
    except Exception:
        return ""


def clean_actors(actors: list[str]) -> list[str]:
    unique: list[str] = []
    for raw in actors:
        name = str(raw).strip()
        if name and name != "-" and name not in unique:
            unique.append(name)
    cleaned: list[str] = []
    for name in unique:
        if any(other != name and other.startswith(name) for other in unique):
            continue
        cleaned.append(name)
    return cleaned


def split_actors_str(text: str) -> list[str]:
    raw = str(text or "").strip()
    if not raw or raw == "-":
        return []
    return clean_actors(_ACTOR_SPLIT_RE.split(raw))


def is_yes(val: object) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, int):
        return val == 1
    return str(val or "").strip().lower() in ("yes", "1", "true")
