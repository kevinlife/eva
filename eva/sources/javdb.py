"""JavDB 直連來源外掛骨架（預留後續獨立實作）。

目前已透過 jav_pilot.py 內建取得 JavDB 評分、投票數與封面；
若未來需要不經 JAV-Pilot 直接抓取 JavDB 詳情頁，只需補完本檔 fetch_by_code()。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from eva.sources.base import BaseMetadataSource, EnrichResult

if TYPE_CHECKING:
    from eva.core.logger import EvaLogger
    from eva.core.settings import EvaSettings


class JavDbSource(BaseMetadataSource):
    """JavDB 直連備援骨架。"""

    source_name = "javdb"

    def __init__(self, settings: EvaSettings, logger: EvaLogger | None = None) -> None:
        self.settings = settings
        self.logger = logger

    def fetch_by_code(self, canonical_code: str, *, fetch_magnets: bool = False) -> EnrichResult | None:
        if self.logger:
            self.logger.debug(f"JavDB 直連外掛尚未啟用（略過 {canonical_code}）")
        return None
