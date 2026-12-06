"""节奏毫秒：同一台设备一颗，100–20000 连续可调。

为什么不只留三档下拉：三档是给「手动点一下」用的，自动化里要的是数——
「日落时从 4000 慢慢收到 800」用 select 只能三跳，用 number 才能线性过渡。
所以节奏有两条腿：

- select.*_节奏    慢 / 中 / 快，写档位（机身折成 4000/2500/1200）
- number.*_节奏毫秒 直接写毫秒，机身原样下发，外设按档位吸附

去重口径必须与 select 完全一致（按 device，机身一颗、每个外设一颗），
否则同一台机身会冒出 13 个毫秒滑条，而且每个都说自己在控全场。
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.components.number.const import NumberDeviceClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import lightopts
from .api import AlienwareError
from .const import DOMAIN
from .coordinator import AlienwareCoordinator

_LOGGER = logging.getLogger(__name__)

MIN_MS = 100
MAX_MS = 20000
STEP_MS = 100


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: AlienwareCoordinator = hass.data[DOMAIN][entry.entry_id]
    known: set[str] = set()

    @callback
    def _add_missing() -> None:
        new_entities = []
        for item in (coordinator.data or {}).get("lights", []):
            # 与 select 同条件：App 报了 tempos 才说明这台设备有节奏概念
            if not item.get("tempos"):
                continue
            scope = lightopts.scope_of(item, "device")
            if not scope or scope in known:
                continue
            if lightopts.tempo_ms_of(item) is None:
                continue
            # 外设节奏毫秒是 v2.28.7 才加进 state 的。老版 App 的外设只有 0/1/2
            # 档位索引，建出来的滑条会把「2」当成 2 毫秒再写回去——读了 capabilities
            # 还说不认 tempo_ms，就别建这颗写不动的实体。
            is_periph = str(item.get("device") or "").startswith("periph:")
            if is_periph and not coordinator.supports("tempo_ms"):
                continue
            known.add(scope)
            new_entities.append(AlienwareTempoMsNumber(coordinator, scope))
        if new_entities:
            async_add_entities(new_entities)

    _add_missing()
    entry.async_on_unload(coordinator.async_add_listener(_add_missing))


class AlienwareTempoMsNumber(CoordinatorEntity[AlienwareCoordinator], NumberEntity):
    """一台设备的节奏毫秒。"""

    _attr_has_entity_name = True
    _attr_native_min_value = MIN_MS
    _attr_native_max_value = MAX_MS
    _attr_native_step = STEP_MS
    _attr_native_unit_of_measurement = "ms"
    _attr_device_class = NumberDeviceClass.DURATION
    _attr_mode = NumberMode.SLIDER
    _attr_icon = "mdi:transition"

    def __init__(self, coordinator: AlienwareCoordinator, scope: str) -> None:
        super().__init__(coordinator)
        self._scope = scope
        serial = (coordinator.data or {}).get("serial") or coordinator.entry.entry_id
        self._attr_unique_id = f"{serial}_tempo_ms_{scope}"

    @property
    def _members(self) -> list[dict[str, Any]]:
        return lightopts.members_of(self.coordinator.data or {}, self._scope, "device")

    @property
    def _item(self) -> dict[str, Any]:
        members = self._members
        return members[0] if members else {}

    @property
    def _payload_light_id(self) -> str:
        return lightopts.payload_light_id(self._members, self._scope)

    @property
    def _is_peripheral(self) -> bool:
        return str(self._item.get("device") or "").startswith("periph:")

    @property
    def name(self) -> str:
        return f"{lightopts.base_name(self._item, self._members, self._scope, 'device')} 节奏毫秒"

    @property
    def device_info(self):
        return self.coordinator.device_info_for(self._item)

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success and bool(self._item)

    @property
    def native_value(self) -> float | None:
        value = lightopts.tempo_ms_of(self._item)
        return float(value) if value is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        value = lightopts.tempo_ms_of(self._item)
        return {
            "tempo_ms": value,
            "tempo_title": lightopts.tempo_title(value),
            "applies_to": f"{len(self._members)} 个灯区（改一个等于改全部）"
            if len(self._members) > 1
            else str(self._item.get("name") or ""),
            # 外设走官方三档，滑到 3800 也会落到 4000；写在属性里省得用户
            # 以为是没生效
            "resolution": "外设只支持三档（4000 / 2500 / 1200，按下发值就近取档）"
            if self._is_peripheral
            else "连续可调（100–20000 ms）",
        }

    async def async_set_native_value(self, value: float) -> None:
        # 100 的下限是 App 侧的硬约束（小于 100 会被当成档位索引），这里先夹一次
        ms = int(max(MIN_MS, min(MAX_MS, round(value))))
        try:
            await self.coordinator.api.async_set_light(
                self._payload_light_id, {"tempo_ms": ms}
            )
        except AlienwareError as err:
            raise HomeAssistantError(f"设置节奏毫秒失败：{err}") from err

        # 乐观更新：整台设备的灯区一起改，否则机身 13 个灯区里只有被下发的那
        # 一区回显新值，其余还挂着旧毫秒，界面看起来像只改了一角
        patch = {"tempo_ms": ms, "tempo_title": lightopts.tempo_title(ms)}
        for member in self._members or [{}]:
            light_id = member.get("id")
            if light_id:
                self.coordinator.async_apply_light_patch(str(light_id), patch)
