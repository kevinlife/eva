"""DMM / FANZA 直連來源外掛骨架（預留後續補齊官方高畫質封面與老片資料）。

未來需補完時，可使用 eva.sources.common.HttpClient（透過 EVA_HTTP_PROXY）
在此檔案實作 fetch_by_code()，主程式無須任何修改。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from eva.sources.base import BaseMetadataSource, EnrichResult

if TYPE_CHECKING:
    from eva.core.logger import EvaLogger
    from eva.core.settings import EvaSettings


class DmmFanzaSource(BaseMetadataSource):
    """DMM / FANZA 直連備援骨架。"""

    source_name = "dmm_fanza"

    def __init__(self, settings: EvaSettings, logger: EvaLogger | None = None) -> None:
        self.settings = settings
        self.logger = logger

    def fetch_by_code(self, canonical_code: str, *, fetch_magnets: bool = False) -> EnrichResult | None:
        if self.logger:
            self.logger.debug(f"DMM/FANZA 直連外掛尚未啟用（略過 {canonical_code}）")
        return None
