"""轮询协调器。

选轮询而不是让 App 推送，是因为 HA 侧推送需要长期令牌 + 自己维护实体注册，
收益抵不上复杂度。10 秒一次的本地请求，代价可以忽略。

设备拓扑在这里定义（v1.3.0 起）：

    宿主电脑（iMac / Mac mini …）        identifiers = (domain, serial)
      ├─ Alienware 机身（仅当真接着灯控） identifiers = (domain, serial_chassis)，via 宿主
      └─ 外设（AW558 鼠标等）             identifiers = (domain, serial_periph:xx_yy)，via 宿主

分三层的理由：一台 iMac 上根本没有 Alienware 机身灯控，把 13 个灯区挂到
「Alienware」设备下会让人以为这机器会亮；反过来有本体的机器上，把机身灯和
iMac 的风扇温度塞进同一张卡片也不对——那是两件不同的实物。
"""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import AlienwareApi, AlienwareAuthError, AlienwareConnectionError
from .const import DEFAULT_SCAN_INTERVAL, DOMAIN, MANUFACTURER
from .naming import GENERIC_NAMES, peripheral_model, peripheral_name
from .periph_orphans import active_periph_keys
from .prune import async_prune_orphan_peripherals

_LOGGER = logging.getLogger(__name__)


class AlienwareCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, api: AlienwareApi
    ) -> None:
        interval = entry.options.get("scan_interval", DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=int(interval)),
        )
        self.entry = entry
        self.api = api
        # App 在 /info 里自报的能力（v2.29.2 起）；拿不到就是空表，按「老版 App」对待
        self.capabilities: dict[str, Any] = {}
        # 宿主设备在注册表中的 id，首刷后先把宿主落库并缓存；子设备优先用 via_device_id 挂接
        self._parent_device_id: str | None = None
        # 外设设备连续缺失的轮数：在线键清零，持续缺失累加，到阈值由 prune 清掉
        self._periph_miss: dict[str, int] = {}

    async def async_ensure_host_device(self) -> None:
        """首刷后先把宿主设备落库，缓存其注册表 id。

        官方迁移口径：自己创建 via 设备时，直接用 ``async_get_or_create``
        返回的 ``DeviceEntry.id``，不必再按 identifier 反查。这样机身 / 外设
        子设备在 setup 注册时 ``via_device_id`` 一次命中，避免首次接入因宿主
        尚未落库而回退旧的 ``via_device`` 元组。注册表异常只记日志、不挡启动。
        """
        from homeassistant.helpers import device_registry as dr

        try:
            registry = dr.async_get(self.hass)
            data = self.data or {}
            host = data.get("host") or {}
            device = registry.async_get_or_create(
                config_entry=self.entry,
                identifiers={(DOMAIN, self.serial_key)},
                name=host.get("name") or data.get("name") or "AlienMAC",
                manufacturer=host.get("vendor") or MANUFACTURER,
                model=host.get("model") or data.get("model") or "Mac",
                sw_version=host.get("os") or data.get("app_version"),
                serial_number=str(data.get("serial")) if data.get("serial") else None,
            )
            self._parent_device_id = device.id
        except Exception as err:  # noqa: BLE001 - 兜底，不挡启动
            _LOGGER.debug("宿主设备预注册失败：%s", err)

    def supports(self, capability: str) -> bool:
        """这台 App 认不认某项能力。空表 = 老版 App，当作什么新能力都没有。"""
        return bool(self.capabilities.get(capability))

    def async_apply_light_patch(self, light_id: str, patch: dict[str, Any]) -> None:
        """把刚下发的指令先写进本地数据。

        为什么不直接等刷新：App 收到指令后要先跟硬件握手、再回读状态，立刻拉
        取多半还是旧值，HA 上就表现成「点了开关过十几秒才变」。先在本地落一份
        目标值让界面跟手，真实值由下一轮轮询校准。
        """
        data = self.data or {}
        for item in data.get("lights") or []:
            if item.get("id") == light_id:
                item.update(patch)
                break
        self.async_set_updated_data(data)
        self.hass.async_create_task(self._async_calibrate())

    async def _async_calibrate(self, delay: float = 2.5) -> None:
        """乐观更新后补一次真实读数，把硬件握手期间的偏差纠正回来。"""
        await asyncio.sleep(delay)
        await self.async_request_refresh()

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            return await self.api.async_get_state()
        except AlienwareAuthError as err:
            # 令牌被换掉（App 里重新生成）时直接把用户带到「重新验证」，
            # 填一次新令牌就恢复。不这样做的话，用户只能删条目重建，
            # 而重建会把 entity_id 和已经写好的自动化全弄丢。
            self.entry.async_start_reauth(self.hass)
            raise UpdateFailed(f"令牌被拒绝：{err}") from err
        except AlienwareConnectionError as err:
            raise UpdateFailed(f"连不上 AlienMAC：{err}") from err
        except Exception as err:  # noqa: BLE001 - 兜底，避免 coordinator 直接炸
            raise UpdateFailed(f"读取失败：{err}") from err

    # ---- 设备拓扑 ----

    def async_prune_orphan_peripherals(self) -> None:
        """轮询刷新后清理连续多轮不上报的外设孤儿。

        机器关机 / 连不上时 ``last_update_success`` 为 False，这一轮不计数——
        拔外设和断网必须区分开，否则开机还没拉到状态就会把实体删光。
        """
        if not self.last_update_success or not self.data:
            return
        active = active_periph_keys(self.data.get("peripherals"))
        for key in list(self._periph_miss):
            if key in active:
                self._periph_miss.pop(key, None)
        try:
            async_prune_orphan_peripherals(
                self.hass, self.entry, self.data, self._periph_miss
            )
        except Exception as err:  # noqa: BLE001 - 清理失败不挡集成运行
            _LOGGER.debug("外设孤儿清理失败：%s", err)

    @property
    def serial_key(self) -> str:
        return str((self.data or {}).get("serial") or self.entry.entry_id)

    @property
    def host_info(self) -> DeviceInfo:
        """跑 AlienMAC 的这台 Mac。

        identifiers 沿用最早的 (DOMAIN, serial) 不变：这样 v1.2 之前的实体、
        entity_id 和自动化都不用迁移，只是设备卡片标题从「Alienware」变成主机名。
        """
        data = self.data or {}
        host = data.get("host") or {}
        serial = data.get("serial")
        return DeviceInfo(
            identifiers={(DOMAIN, self.serial_key)},
            name=host.get("name") or data.get("name") or "AlienMAC",
            manufacturer=host.get("vendor") or MANUFACTURER,
            model=host.get("model") or data.get("model") or "Mac",
            sw_version=host.get("os") or data.get("app_version"),
            serial_number=str(serial) if serial else None,
        )

    @property
    def _via_link(self) -> dict[str, Any]:
        """子设备挂父节点的字段。

        ``via_device``（按 identifier 元组挂父）在 2027.8 起被移除，这里只用
        ``via_device_id``。父设备 id 由 ``async_ensure_host_device`` 在转发平台
        之前拿好；万一那次预注册失败，就退化成不挂父节点——顶多设备树里多出一
        层平级设备，也不会让实体建不出来，更不会天天刷弃用告警。
        """
        if self._parent_device_id:
            return {"via_device_id": self._parent_device_id}
        return {}

    @property
    def chassis_info(self) -> DeviceInfo | None:
        """Alienware 机身。App 报 lighting.available=false 时这台设备不存在。"""
        lighting = (self.data or {}).get("lighting") or {}
        if not lighting.get("available"):
            return None
        name = str(lighting.get("model") or "Alienware")
        return DeviceInfo(
            identifiers={(DOMAIN, f"{self.serial_key}_chassis")},
            name=name,
            manufacturer=MANUFACTURER,
            model=name,
            sw_version=lighting.get("firmware") or None,
            **self._via_link,
        )

    def peripheral_info(self, key: str, name: str = "") -> DeviceInfo:
        """外设：挂父节点指向宿主，HA 里显示成宿主下的子设备。

        设备名由 naming.py 统一裁决：优先外设列表里的型号短名（AW558），
        条目自己报的「灯」这类泛称永远不算数。灯、传感器、连接状态三个平台
        都从这里取名，避免同一台设备被叫成两个名字来回改。
        """
        peripherals = (self.data or {}).get("peripherals") or []
        item: dict[str, Any] = {"device": key}
        if name and name not in GENERIC_NAMES:
            item["label"] = name
        return DeviceInfo(
            identifiers={(DOMAIN, f"{self.serial_key}_{key}")},
            name=peripheral_name(item, peripherals),
            manufacturer=MANUFACTURER,
            model=peripheral_model(item, peripherals),
            **self._via_link,
        )

    def device_info_for(self, item: dict[str, Any] | None) -> DeviceInfo:
        """按数据项的 device 字段决定这条实体挂在哪台设备下。

        老版 App 不带 device 字段，一律落到宿主——也就是 v1.2 的行为。
        """
        item = item or {}
        key = str(item.get("device") or "")
        if key == "chassis":
            return self.chassis_info or self.host_info
        if key.startswith("periph:"):
            # 条目自己的 name 常常只是「灯」，设备名交给 peripheral_info 按
            # 外设列表里的型号裁决（见 naming.py）。
            return self.peripheral_info(key, str(item.get("label") or ""))
        return self.host_info

    @property
    def device_info(self) -> DeviceInfo:
        """历史接口：老平台代码用它拿「那台设备」，语义就是宿主。"""
        return self.host_info


type AlienwareConfigEntry = ConfigEntry[AlienwareCoordinator]
