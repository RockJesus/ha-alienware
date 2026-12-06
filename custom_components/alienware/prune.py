"""清理不再提供的实体。

v1.3.0 把设备拆成宿主 / 机身 / 外设三层，同时不再给「没有真机身」的机器推那
13 个灯区。但 HA 的实体注册表不会因为这一轮没建就把旧实体删掉——它们会变成
unavailable 一直挂在那儿，自动化里还会被误选。所以每轮 setup 后按「这一轮实际
提供的 unique_id 集合」对账，把多余的删掉。

只在数据完整（有 host 段、有 serial）时执行：旧版 App 或刚连上时字段不全，
宁可留着也不误删。
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

_LOGGER = logging.getLogger(__name__)

_PLATFORM_DOMAINS = {"light", "select", "number", "sensor", "binary_sensor"}


def _expected_unique_ids(data: dict[str, Any], serial: str) -> set[str]:
    ids: set[str] = set()

    for item in data.get("lights") or []:
        light_id = item.get("id")
        if not light_id:
            continue
        ids.add(f"{serial}_{light_id}")
        # 效果下拉：凡是有 effects 的灯都有一颗（含 group 与外设灯）
        if item.get("effects"):
            ids.add(f"{serial}_effect_{light_id}")
        # 节奏下拉：慢 / 中 / 快。按设备去重——机身那一颗是全场共用，
        # 所以唯一键用 device 而不是 light_id，13 个灯区只留一个实体
        if item.get("tempos"):
            scope = str(item.get("device") or light_id)
            ids.add(f"{serial}_tempo_{scope}")
            # 节奏毫秒：与下拉同作用域，一台设备一颗（v1.4.8 起）
            ids.add(f"{serial}_tempo_ms_{scope}")

    climate = data.get("climate") or {}
    for key in climate:
        ids.add(f"{serial}_temp_{key}")
    for key in data.get("climate_missing") or {}:
        if key not in climate:
            ids.add(f"{serial}_temp_{key}_note")

    for fan in data.get("fans") or []:
        index = fan.get("index")
        if index is not None:
            ids.add(f"{serial}_fan_{int(index)}")

    for item in data.get("peripherals") or []:
        pid = item.get("id")
        if not pid:
            continue
        ids.add(f"{serial}_periph_{pid}")
        if item.get("dpi_stages"):
            ids.add(f"{serial}_periph_{pid}_dpi")
        if item.get("report_rate_ms") is not None:
            ids.add(f"{serial}_periph_{pid}_rate")

    if data.get("lighting") is not None:
        ids.add(f"{serial}_light_control")

    return ids


def async_prune_orphans(
    hass: HomeAssistant, entry: ConfigEntry, data: dict[str, Any]
) -> None:
    serial = data.get("serial")
    if not serial or not data.get("host"):
        # 老版 App 没有 host 段，字段不全时报出的集合不可信，直接跳过
        return
    serial = str(serial)
    expected = _expected_unique_ids(data, serial)

    registry = er.async_get(hass)
    removed = 0
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.domain not in _PLATFORM_DOMAINS:
            continue
        if entity.unique_id in expected:
            continue
        _LOGGER.info(
            "移除这一轮不再提供的实体 %s（unique_id=%s）",
            entity.entity_id,
            entity.unique_id,
        )
        registry.async_remove(entity.entity_id)
        removed += 1

    if removed:
        _LOGGER.info("本轮清理了 %s 个多余实体", removed)
