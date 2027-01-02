"""來源註冊表：依 .env 的 EVA_ENRICH_SOURCES 動態組裝可插拔 Fallback 鏈。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from eva.sources.base import BaseMetadataSource
from eva.sources.dmm_fanza import DmmFanzaSource
from eva.sources.fc2db import Fc2DbSource
from eva.sources.jav_pilot import JavPilotSource
from eva.sources.javbus import JavBusSource
from eva.sources.javdb import JavDbSource

if TYPE_CHECKING:
    from eva.core.logger import EvaLogger
    from eva.core.settings import EvaSettings

SOURCE_FACTORIES: dict[str, Callable[[EvaSettings, EvaLogger | None], BaseMetadataSource]] = {
    "fc2db": lambda s, l: Fc2DbSource(s, l),
    "jav_pilot": lambda s, l: JavPilotSource(s, l),
    "javbus": lambda s, l: JavBusSource(s, l),
    "javdb": lambda s, l: JavDbSource(s, l),
    "dmm_fanza": lambda s, l: DmmFanzaSource(s, l),
}


def build_enrich_sources(
    settings: EvaSettings,
    logger: EvaLogger | None = None,
    names: list[str] | None = None,
) -> list[BaseMetadataSource]:
    """依指定順序建立 Metadata 來源實例清單。"""
    wanted = names if names is not None else settings.enrich_sources
    out: list[BaseMetadataSource] = []
    for name in wanted:
        key = name.strip().lower()
        factory = SOURCE_FACTORIES.get(key)
        if factory is None:
            if logger:
                logger.warning(f"未知的來源名稱，已略過：{name}")
            continue
        out.append(factory(settings, logger))
    return out
