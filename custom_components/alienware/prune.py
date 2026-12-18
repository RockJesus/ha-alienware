"""清理 v1.3.0 设备分层之前的机身灯区残留实体。

v1.3.0 把设备拆成宿主 / 机身 / 外设三层，同时不再给「没有真机身灯控」的机器推那
13 个灯区和两个聚合灯。HA 的实体注册表不会因为这一轮没建就把旧实体删掉——它们
会变成 unavailable 一直挂在那儿，自动化里还会被误选。

这里只做一件很窄的事：判定全部交给 ``legacy.legacy_entities_to_remove``（纯函数、
有单测），本模块只负责读写实体注册表。思路是**白名单**——只认固定的机身灯 id 表，
只有这一轮明确报 ``lighting.available is false`` 才动手，仍在报的灯一律不碰。

不做「按本轮 unique_id 集合对账」的全量清扫：轮询本来就会合理地少报东西——机身灯
在没接管机身灯控时不下发、外设灯与鼠标相关传感器只在插着鼠标时才有、某个温度键读
不到时也会缺一条。一次少报就把注册表删掉，等它回来就是新实体，改名、区域、历史全丢。
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .legacy import legacy_entities_to_remove

_LOGGER = logging.getLogger(__name__)

_PLATFORM_DOMAINS = {"light", "select", "number", "sensor", "binary_sensor"}


def async_prune_orphans(
    hass: HomeAssistant, entry: ConfigEntry, data: dict[str, Any]
) -> None:
    registry = er.async_get(hass)
    entries = [
        entity
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id)
        if entity.domain in _PLATFORM_DOMAINS
    ]

    removable = legacy_entities_to_remove(
        data.get("serial"), data, {entity.unique_id for entity in entries}
    )
    if not removable:
        return

    removed = 0
    for entity in entries:
        if entity.unique_id not in removable:
            continue
        _LOGGER.debug(
            "移除 v1.3.0 之前的机身灯残留实体 %s（unique_id=%s）",
            entity.entity_id,
            entity.unique_id,
        )
        registry.async_remove(entity.entity_id)
        removed += 1

    if removed:
        _LOGGER.info("清理了 %s 个 v1.3.0 之前的机身灯残留实体", removed)
