"""温度与风扇转速传感器。

温度项固定 4 个（CPU / GPU / 机身 / 内存），但只在 App 端真的报了值或
明确给出了 null 字段时才建实体——Intel + VirtualSMC 的机器读不到 GPU 温区，
不建实体比建一只永远未知的干净。
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CLIMATE_KEYS, DOMAIN
from .coordinator import AlienwareCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: AlienwareCoordinator = hass.data[DOMAIN][entry.entry_id]
    known: set[str] = set()

    @callback
    def _add_missing() -> None:
        data = coordinator.data or {}
        new_entities: list[SensorEntity] = []

        climate = data.get("climate") or {}
        for key, label in CLIMATE_KEYS.items():
            if key not in climate:
                continue
            uid = f"temp_{key}"
            if uid in known:
                continue
            known.add(uid)
            new_entities.append(AlienwareTemperature(coordinator, key, label))

        # 缺的那几格不建温度实体，但把原因建成诊断实体：
        # 用户看到「没有 GPU 温度」时能自己判断是机型不暴露，而不是集成坏了。
        for key, reason in (data.get("climate_missing") or {}).items():
            if key in climate:
                continue
            uid = f"temp_{key}_note"
            if uid in known:
                continue
            known.add(uid)
            new_entities.append(
                AlienwareClimateNote(coordinator, key, CLIMATE_KEYS.get(key, key))
            )

        for fan in data.get("fans") or []:
            index = fan.get("index")
            if index is None:
                continue
            uid = f"fan_{index}"
            if uid in known:
                continue
            known.add(uid)
            new_entities.append(AlienwareFanSpeed(coordinator, int(index)))

        if new_entities:
            async_add_entities(new_entities)

    _add_missing()
    entry.async_on_unload(coordinator.async_add_listener(_add_missing))


class _BaseSensor(SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator: AlienwareCoordinator) -> None:
        self.coordinator = coordinator
        self._serial = (coordinator.data or {}).get("serial") or coordinator.entry.entry_id

    @property
    def device_info(self):
        # 温度、风扇转速都是宿主这台 Mac 的读数，不属于 Alienware 机身
        return self.coordinator.host_info

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success


class AlienwareTemperature(_BaseSensor):
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_suggested_display_precision = 1

    def __init__(
        self, coordinator: AlienwareCoordinator, key: str, label: str
    ) -> None:
        super().__init__(coordinator)
        self._key = key
        self._attr_name = label
        self._attr_unique_id = f"{self._serial}_temp_{key}"

    @property
    def native_value(self) -> float | None:
        value = (self.coordinator.data or {}).get("climate", {}).get(self._key)
        if value is None:
            return None
        try:
            return round(float(value), 1)
        except (TypeError, ValueError):
            return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        # 这个数是从哪读的（SMC 键名，或显卡驱动的 NVAccel·Temperature）。
        # Intel 机器 SMC 里根本没有 GPU 温度，用户问「凭什么不是 SMC」时这行就是答案。
        source = ((self.coordinator.data or {}).get("climate_source") or {}).get(self._key)
        return {"source": source} if source else {}


class AlienwareClimateNote(_BaseSensor):
    """某一格温度为什么没有值的说明。"""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:help-circle-outline"

    def __init__(
        self, coordinator: AlienwareCoordinator, key: str, label: str
    ) -> None:
        super().__init__(coordinator)
        self._key = key
        self._attr_name = f"{label} 不可用原因"
        self._attr_unique_id = f"{self._serial}_temp_{key}_note"

    @property
    def native_value(self) -> str | None:
        data = self.coordinator.data or {}
        # 这台机器后来开始报了（比如换了机型、装了别的驱动），
        # 说明就撤掉，别留一句已经不成立的解释
        if self._key in (data.get("climate") or {}):
            return None
        return ((data.get("climate_missing") or {}).get(self._key))


class AlienwareFanSpeed(_BaseSensor):
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "rpm"
    _attr_icon = "mdi:fan"

    def __init__(self, coordinator: AlienwareCoordinator, index: int) -> None:
        super().__init__(coordinator)
        self._index = index
        self._attr_name = f"风扇 {index} 转速"
        self._attr_unique_id = f"{self._serial}_fan_{index}"

    def _fan(self) -> dict[str, Any]:
        for fan in (self.coordinator.data or {}).get("fans") or []:
            if int(fan.get("index", -1)) == self._index:
                return fan
        return {}

    @property
    def native_value(self) -> int | None:
        rpm = self._fan().get("rpm")
        return None if rpm is None else int(rpm)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        fan = self._fan()
        max_rpm = fan.get("max_rpm")
        attrs: dict[str, Any] = {}
        if max_rpm:
            attrs["max_rpm"] = int(max_rpm)
            rpm = self.native_value
            if rpm is not None:
                attrs["load"] = round(rpm / int(max_rpm) * 100, 1)
        return attrs
