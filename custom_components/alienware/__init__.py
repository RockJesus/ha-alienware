"""Alienware 灯光与散热接入 Home Assistant。

数据源是 AlienMAC（macOS 端的 Alienware 灯控 App）暴露的本地 HTTP 接口，
这个集成只负责把它翻译成 HA 的实体，不做任何硬件操作。
"""

from __future__ import annotations

import asyncio
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import AlienwareApi
from .const import CONF_TOKEN, DEFAULT_PORT, DOMAIN
from .coordinator import AlienwareCoordinator
from .prune import async_prune_orphans

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.LIGHT,
    Platform.SELECT,
    Platform.NUMBER,
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    session = async_get_clientsession(hass)
    api = AlienwareApi(
        session,
        host=entry.data[CONF_HOST],
        port=entry.data.get(CONF_PORT, DEFAULT_PORT),
        token=entry.data.get(CONF_TOKEN),
    )
    coordinator = AlienwareCoordinator(hass, entry, api)

    # 先问一次能力表，再拉状态：capabilities 决定要不要建「节奏毫秒」这类实体，
    # 反过来先拉状态再补能力，实体已经按旧口径建完了
    try:
        info = await api.async_get_info()
        coordinator.capabilities = info.get("capabilities") or {}
    except Exception:  # noqa: BLE001 - 拿不到就当老版 App，不挡启动
        coordinator.capabilities = {}

    try:
        await coordinator.async_config_entry_first_refresh()
    except Exception as err:  # noqa: BLE001
        raise ConfigEntryNotReady(str(err)) from err

    # 先把宿主设备落库并缓存其注册表 id，机身/外设子设备注册时 via_device_id 一次命中
    await coordinator.async_ensure_host_device()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    # 实体注册是异步落库的，setup 刚返回时新实体的 unique_id 可能还没进注册表；
    # 等几秒再对账，否则会把「刚建好的」也当成多余的删掉。
    entry.async_create_background_task(
        hass,
        _async_prune_later(hass, entry, coordinator),
        "alienware prune orphans",
    )
    return True


async def _async_prune_later(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: AlienwareCoordinator
) -> None:
    await asyncio.sleep(5)
    try:
        async_prune_orphans(hass, entry, coordinator.data or {})
    except Exception as err:  # noqa: BLE001 - 清理失败不该影响集成运行
        _LOGGER.warning("清理多余实体失败：%s", err)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return unloaded


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """选项改了（端口、令牌、间隔）就整条重载，避免半新半旧的状态。"""
    await hass.config_entries.async_reload(entry.entry_id)
