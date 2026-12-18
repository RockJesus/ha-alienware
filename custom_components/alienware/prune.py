"""清理 v1.3.0 设备分层之前的机身灯区残留实体。

v1.3.0 把设备拆成宿主 / 机身 / 外设三层：同一组 identifiers 改指宿主电脑，机身灯区
改挂 ``{serial}_chassis`` 设备。于是 v1.2 及更早建的那 13 个灯区实体成了宿主设备上的
孤儿——它们不会再被刷新，只会一直 unavailable 挂在设备卡上，自动化里还可能被误选。

判定交给 ``legacy.legacy_entities_to_remove``（纯函数、有单测），本模块只做两件读写：
取宿主设备 id、按判定结果删注册表条目。明确不碰机身设备上的实体：那才是当前在用的
机身灯，机身没插（``lighting.available: false``）时它们只是暂时 unavailable，删掉再插
回来就变成新实体，改名、区域、历史全丢。
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN
from .legacy import legacy_entities_to_remove

_LOGGER = logging.getLogger(__name__)

_PLATFORM_DOMAINS = {"light", "select", "number", "sensor", "binary_sensor"}


def _host_device_id(hass: HomeAssistant, serial: str) -> str | None:
    """宿主设备 = identifiers 为 (domain, serial) 的那台；v1.2 起这个键没变过。"""
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, serial)})
    return device.id if device else None


def async_prune_orphans(
    hass: HomeAssistant, entry: ConfigEntry, data: dict[str, Any]
) -> None:
    serial = data.get("serial")
    if not serial:
        return
    serial = str(serial)

    registry = er.async_get(hass)
    entries = [
        entity
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id)
        if entity.domain in _PLATFORM_DOMAINS
    ]

    removable = legacy_entities_to_remove(
        serial,
        _host_device_id(hass, serial),
        data,
        [(entity.unique_id, entity.device_id) for entity in entries],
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
