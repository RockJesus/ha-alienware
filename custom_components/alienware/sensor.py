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
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CLIMATE_KEYS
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
        for key in (data.get("climate_missing") or {}):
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

        # 灯控接管的整体情况：没插本体时也要有一行，否则用户只能去 App 里确认
        if data.get("lighting") is not None:
            if "light_control" not in known:
                known.add("light_control")
                new_entities.append(AlienwareLightControl(coordinator))

        # 外设自己的参数（DPI / 回报率）：App 报了什么就建什么，没报的跳过
        for item in data.get("peripherals") or []:
            pid = item.get("id")
            if not pid:
                continue
            if item.get("dpi_stages"):
                uid = f"periph_{pid}_dpi"
                if uid not in known:
                    known.add(uid)
                    new_entities.append(AlienwarePeripheralDpi(coordinator, pid))
            if item.get("report_rate_ms") is not None:
                uid = f"periph_{pid}_rate"
                if uid not in known:
                    known.add(uid)
                    new_entities.append(AlienwarePeripheralReportRate(coordinator, pid))

        if new_entities:
            async_add_entities(new_entities)

    _add_missing()
    entry.async_on_unload(coordinator.async_add_listener(_add_missing))


class _BaseSensor(CoordinatorEntity[AlienwareCoordinator], SensorEntity):
    """温度 / 风扇 / 外设参数传感器。

    基类是 CoordinatorEntity：协调器每次拉完数据都会回调这些实体重绘，轮询间隔
    也走条目配置（可以低于 30 秒）。自己存 coordinator 而不订阅，HA 只会按 30 秒
    的实体默认轮询去读，配置里改成 5 秒也不生效。
    """

    _attr_has_entity_name = True

    def __init__(self, coordinator: AlienwareCoordinator) -> None:
        super().__init__(coordinator)
        self._serial = (coordinator.data or {}).get("serial") or coordinator.entry.entry_id

    @property
    def device_info(self):
        # 温度、风扇转速都是宿主这台 Mac 的读数，不属于 Alienware 机身
        return self.coordinator.host_info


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


class AlienwareLightControl(_BaseSensor):
    """灯控接管情况：有没有接管、认到几个灯区、走哪一代协议。

    不如把「13 个区」当常量写死——不同机型认到的区数不一样，接上本体后
    这里会自己变成真实值，用户一看就知道有没有认全。
    """

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:led-strip-variant"

    def __init__(self, coordinator: AlienwareCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_name = "灯控"
        self._attr_unique_id = f"{self._serial}_light_control"

    def _info(self) -> dict[str, Any]:
        return (self.coordinator.data or {}).get("lighting") or {}

    @property
    def native_value(self) -> str | None:
        info = self._info()
        if not info.get("available"):
            return "未接管"
        zones = info.get("zones") or 0
        protocol = info.get("protocol")
        return f"已接管 · {zones} 区" + (f" · {protocol}" if protocol else "")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        info = self._info()
        attrs: dict[str, Any] = {
            "available": bool(info.get("available")),
            "zones": info.get("zones"),
        }
        for key in ("protocol", "model", "firmware"):
            if info.get(key):
                attrs[key] = info[key]
        return attrs


class _PeripheralSensor(_BaseSensor):
    """挂在外设设备下的小传感器。"""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: AlienwareCoordinator, pid: str) -> None:
        super().__init__(coordinator)
        self._pid = pid

    def _current(self) -> dict[str, Any]:
        for item in (self.coordinator.data or {}).get("peripherals") or []:
            if item.get("id") == self._pid:
                return item
        return {}

    @property
    def device_info(self):
        item = self._current()
        key = str(item.get("device") or f"periph:{self._pid}")
        label = item.get("label") or item.get("name") or self._pid
        return self.coordinator.peripheral_info(key, str(label))


class AlienwarePeripheralDpi(_PeripheralSensor):
    _attr_icon = "mdi:dots-grid"

    def __init__(self, coordinator: AlienwareCoordinator, pid: str) -> None:
        super().__init__(coordinator, pid)
        self._attr_name = "DPI 档位"
        self._attr_unique_id = f"{self._serial}_periph_{pid}_dpi"

    @property
    def native_value(self) -> str | None:
        stages = self._current().get("dpi_stages") or []
        if not stages:
            return None
        return " / ".join(str(int(v)) for v in stages)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        stages = self._current().get("dpi_stages") or []
        return {"stages": [int(v) for v in stages], "count": len(stages)}


class AlienwarePeripheralReportRate(_PeripheralSensor):
    _attr_icon = "mdi:timer-outline"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "ms"

    def __init__(self, coordinator: AlienwareCoordinator, pid: str) -> None:
        super().__init__(coordinator, pid)
        self._attr_name = "回报率"
        self._attr_unique_id = f"{self._serial}_periph_{pid}_rate"

    @property
    def native_value(self) -> int | None:
        ms = self._current().get("report_rate_ms")
        return None if ms is None else int(ms)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        ms = self.native_value
        # 玩家更习惯看 Hz（1000Hz 比 1ms 顺口），两个都给
        return {"hz": round(1000 / ms) if ms else None}
