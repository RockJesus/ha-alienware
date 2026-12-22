"""Alienware 灯光与散热接入 Home Assistant。

数据源是 AlienMAC（macOS 端的 Alienware 灯控 App）暴露的本地 HTTP 接口，
这个集成只负责把它翻译成 HA 的实体，不做任何硬件操作。
"""

from __future__ import annotations

import asyncio
import logging

from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceEntry

from .api import AlienwareApi
from .const import CONF_TOKEN, DEFAULT_PORT
from .coordinator import AlienwareConfigEntry, AlienwareCoordinator
from .prune import async_prune_orphans

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.LIGHT,
    Platform.SELECT,
    Platform.NUMBER,
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
]


async def async_setup_entry(hass: HomeAssistant, entry: AlienwareConfigEntry) -> bool:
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

    entry.runtime_data = coordinator

    _async_label_entry_title(hass, entry, coordinator.data or {})
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    # 只清 v1.3.0 设备分层之前的机身灯残留（固定白名单，且必须先刷出「没接管机身灯控」
    # 才会动手）；等首刷结果落定再跑，避免拿空数据判断。
    entry.async_create_background_task(
        hass,
        _async_prune_later(hass, entry, coordinator),
        "alienware prune legacy chassis lights",
    )

    # 后续每轮刷新后顺手清理连续多轮不上报的外设孤儿（阈值见 prune.py）。
    def _on_coordinator_update() -> None:
        coordinator.async_prune_orphan_peripherals()

    coordinator.async_add_listener(_on_coordinator_update)
    return True


def _async_label_entry_title(
    hass: HomeAssistant, entry: AlienwareConfigEntry, data: dict
) -> None:
    """给已有条目补上机器名，让两台 AlienMAC 在「设备与服务」里分得开。

    App 早期版本的 name 只报机型，iMac 和 17 R4 都可能落成「Alienware」，
    列表里两条一模一样的条目，用户只能靠点进去看地址猜。
    这里用状态里的 host.name 把标题补全；新版本 App 的 name 本来就带机器名，
    判断一下就跳过，不会越改越长。
    """
    host = str((data.get("host") or {}).get("name") or "").strip()
    name = str(data.get("name") or "").strip()
    if not host or not name:
        return
    # 用「标题是否已经以 · 机器名 结尾」判断：17 R4 的机型名本身含 Alienware，
    # 按子串判断会把机器名当成写过，两台同型号就又分不开了
    suffix = f" · {host}".lower()
    if suffix in name.lower() or suffix in entry.title.lower():
        return
    hass.config_entries.async_update_entry(entry, title=f"{name} · {host}")


async def _async_prune_later(
    hass: HomeAssistant, entry: AlienwareConfigEntry, coordinator: AlienwareCoordinator
) -> None:
    await asyncio.sleep(5)
    try:
        async_prune_orphans(hass, entry, coordinator.data or {})
    except Exception as err:  # noqa: BLE001 - 清理失败不该影响集成运行
        _LOGGER.warning("清理旧机身灯残留实体失败：%s", err)


async def async_unload_entry(hass: HomeAssistant, entry: AlienwareConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_update_listener(hass: HomeAssistant, entry: AlienwareConfigEntry) -> None:
    """选项改了（端口、令牌、间隔）就整条重载，避免半新半旧的状态。"""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_remove_config_entry_device(
    hass: HomeAssistant,
    entry: AlienwareConfigEntry,
    device: DeviceEntry,
) -> bool:
    """允许 HA 从注册表删除设备（解锁 ``supports_remove_device``）。

    缺这个回调时条目被当成不支持删设备：孤儿实体删完后，空设备卡片也会被
    注册表挡住。集成只翻译状态、不反向绑定硬件，设备可以随实体一并移除。
    """
    return True
