"""所有外部與本機來源共用的標準資料契約與抽象介面。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ParsedMetadata:
    """標準化作品 Metadata。"""

    source: str
    raw_code: str | None = None
    title: str | None = None
    original_title: str | None = None
    release_date: str | None = None
    actors: list[str] = field(default_factory=list)
    director: str | None = None
    maker: str | None = None
    series: str | None = None
    source_key: str | None = None
    source_url: str | None = None
    cover_url: str | None = None
    rating: float | None = None
    votes: int | None = None
    query_note: str | None = None
    raw_json: str | None = None

    def has_core_fields(self) -> bool:
        return bool(self.title or self.release_date or self.actors or self.maker or self.director)


@dataclass
class ParsedMagnet:
    """標準化磁力連結資料。"""

    info_hash: str
    magnet_uri: str
    dn: str = ""
    size_text: str = "-"
    size_bytes: int = 0
    is_4k: int = 0
    is_ltx: int = 0
    has_ch_sub: int = 0
    is_uncensored: int = 0
    source_url: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "info_hash": self.info_hash,
            "magnet_uri": self.magnet_uri,
            "dn": self.dn,
            "size_text": self.size_text,
            "size_bytes": self.size_bytes,
            "is_4k": self.is_4k,
            "is_ltx": self.is_ltx,
            "has_ch_sub": self.has_ch_sub,
            "is_uncensored": self.is_uncensored,
            "source_url": self.source_url,
        }


@dataclass
class EnrichResult:
    """單次查詢回傳的 Metadata（含可選磁力）。"""

    metadata: ParsedMetadata
    magnets: list[ParsedMagnet] = field(default_factory=list)


class BaseMetadataSource(ABC):
    """單一番號 Metadata 與封面補完來源抽象介面。"""

    source_name: str = "unknown"

    @abstractmethod
    def fetch_by_code(self, canonical_code: str, *, fetch_magnets: bool = False) -> EnrichResult | None:
        """依標準番號查詢 Metadata 與封面網址，查無結果或失敗回傳 None。"""


class BaseDiscoverySource(ABC):
    """榜單／演員／關鍵字批次探索與磁力擷取來源抽象介面。"""

    source_name: str = "unknown"

    @abstractmethod
    def discover(self, spec: str) -> list[EnrichResult]:
        """依規格字串探索並回傳標準化結果清單。"""
