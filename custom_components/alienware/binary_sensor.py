"""外设连接状态。

鼠标拔了、键盘休眠，这些在 HA 里应该表现为“不可用”，
不然自动化会对着一个已经不在的设备下指令。
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import AlienwareConfigEntry, AlienwareCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AlienwareConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    known: set[str] = set()

    @callback
    def _add_missing() -> None:
        new_entities = []
        for item in (coordinator.data or {}).get("peripherals") or []:
            periph_id = item.get("id")
            if not periph_id or periph_id in known:
                continue
            known.add(periph_id)
            new_entities.append(AlienwarePeripheralConnected(coordinator, periph_id))
        if new_entities:
            async_add_entities(new_entities)

    _add_missing()
    entry.async_on_unload(coordinator.async_add_listener(_add_missing))


class AlienwarePeripheralConnected(
    CoordinatorEntity[AlienwareCoordinator], BinarySensorEntity
):
    """鼠标/键盘是否在线。

    继承 CoordinatorEntity 才会跟着协调器刷新：自己存 coordinator 不订阅的话，
    实体只能吃 HA 30 秒的默认轮询，拔掉外设要等半分钟才变。
    """

    _attr_has_entity_name = True
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(self, coordinator: AlienwareCoordinator, periph_id: str) -> None:
        super().__init__(coordinator)
        self._periph_id = periph_id
        serial = (coordinator.data or {}).get("serial") or coordinator.entry.entry_id
        self._attr_unique_id = f"{serial}_periph_{periph_id}"

    def _item(self) -> dict[str, Any]:
        for item in (self.coordinator.data or {}).get("peripherals") or []:
            if item.get("id") == self._periph_id:
                return item
        return {}

    @property
    def name(self) -> str:
        item = self._item()
        # 优先用 App 给的短名（AW558），全称会把实体名撑到 UI 截断
        label = item.get("label") or item.get("name") or self._periph_id
        return f"{label} 连接"

    @property
    def device_info(self):
        item = self._item()
        key = str(item.get("device") or f"periph:{self._periph_id}")
        label = item.get("label") or item.get("name") or self._periph_id
        return self.coordinator.peripheral_info(key, str(label))

    @property
    def is_on(self) -> bool:
        return bool(self._item().get("connected"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        item = self._item()
        attrs = {}
        if item.get("category"):
            attrs["类别"] = item["category"]
        if item.get("vid_pid"):
            attrs["vid_pid"] = item["vid_pid"]
        return attrs
