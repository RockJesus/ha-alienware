"""灯区效果下拉。

light 实体本身带 LightEntityFeature.EFFECT，但 HA 的灯卡片不一定把效果列表摊
出来，自动化里也没有「选效果」这种动作（只有 light.turn_on 的 effect 参数，
写自动化时要背 effect 字符串）。单独给每个 rgb 灯区一个 select：

- 仪表盘上直接挑，当前值是这一区正在跑的效果
- 自动化里选 select.select_option 就行，不用记 effect 名
- 只要 App 报了 effects 就建：机身灯区、整机/键盘聚合灯、AW558 外设灯都有自己的
  预设动画，只给 kind=rgb 建会让外设灯在 HA 里少一整套选项。宏键只吃亮度、电源键
  是开关，App 不给它们报 effects，自然不会建。
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import AlienwareError
from .const import DOMAIN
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
        new_entities = []
        for item in (coordinator.data or {}).get("lights", []):
            light_id = item.get("id")
            # 没有 effects 数组就不建（老版 App 不报这个字段，宏键/电源键也不报）
            if not light_id or not item.get("effects"):
                continue
            if light_id in known:
                continue
            known.add(light_id)
            new_entities.append(AlienwareEffectSelect(coordinator, light_id))
        if new_entities:
            async_add_entities(new_entities)

    _add_missing()
    entry.async_on_unload(coordinator.async_add_listener(_add_missing))


class AlienwareEffectSelect(CoordinatorEntity[AlienwareCoordinator], SelectEntity):
    """同 light：跟着协调器走，灯那边改效果时这里的下拉也要跟着回显。"""

    _attr_has_entity_name = True
    _attr_icon = "mdi:animation-play"

    def __init__(self, coordinator: AlienwareCoordinator, light_id: str) -> None:
        super().__init__(coordinator)
        self._light_id = light_id
        serial = (coordinator.data or {}).get("serial") or coordinator.entry.entry_id
        self._attr_unique_id = f"{serial}_effect_{light_id}"

    @property
    def _item(self) -> dict[str, Any]:
        for item in (self.coordinator.data or {}).get("lights", []):
            if item.get("id") == self._light_id:
                return item
        return {}

    @property
    def name(self) -> str:
        # 灯实体叫「键盘左」，这里叫「键盘左 效果」，两者在同一个设备下并排。
        # 外设的灯名带了设备短名前缀时要剥掉，否则会变成「AW558 AW558 灯 效果」
        item = self._item
        raw = str(item.get("name") or self._light_id)
        label = item.get("label")
        if label and raw.startswith(str(label)):
            raw = raw[len(str(label)):].strip() or raw
        return f"{raw} 效果"

    @property
    def device_info(self):
        return self.coordinator.device_info_for(self._item)

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success and bool(self._item)

    @property
    def options(self) -> list[str]:
        return list(self._item.get("effects") or [])

    @property
    def current_option(self) -> str | None:
        effect = self._item.get("effect")
        # App 报了个不在列表里的值（旧版 App / 官方动画名）时返回 None，
        # 让 HA 显示「未知」而不是硬塞一个下拉里没有的选项
        return effect if effect in self.options else None

    async def async_select_option(self, option: str) -> None:
        try:
            await self.coordinator.api.async_set_light(
                self._light_id, {"effect": option}
            )
        except AlienwareError as err:
            raise HomeAssistantError(f"切效果失败：{err}") from err
        # 同 light：先乐观更新，避免下拉要等一轮轮询才回显
        self.coordinator.async_apply_light_patch(self._light_id, {"effect": option})
