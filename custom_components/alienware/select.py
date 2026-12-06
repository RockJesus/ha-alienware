"""灯的下拉选择实体：效果 + 节奏。

light 实体本身带 LightEntityFeature.EFFECT，但 HA 的灯卡片不一定把效果列表摊
出来，自动化里也没有「选效果」这种动作（只有 light.turn_on 的 effect 参数，
写自动化时要背 effect 字符串）。所以每盏灯单独配两个 select：

- 「效果」：渐变 / 脉冲 / 呼吸 …，只要 App 报了 effects 就建
- 「节奏」：慢 / 中 / 快，只要 App 报了 tempos 就建

这样仪表盘上直接挑，自动化里 select.select_option 就行，不用记字符串。
宏键只吃亮度、电源键是开关，App 不给它们报这两个字段，自然不会建。
"""

from __future__ import annotations

import logging
from typing import Any, ClassVar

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
    known: dict[str, set[str]] = {"effect": set(), "tempo": set()}

    @callback
    def _add_missing() -> None:
        new_entities = []
        for item in (coordinator.data or {}).get("lights", []):
            light_id = item.get("id")
            if not light_id:
                continue
            for cls in (AlienwareEffectSelect, AlienwareTempoSelect):
                if light_id in known[cls.kind]:
                    continue
                # 没有对应数组就不建（老版 App 不报这些字段，宏键/电源键也不报）
                if not item.get(cls.options_key):
                    continue
                known[cls.kind].add(light_id)
                new_entities.append(cls(coordinator, light_id))
        if new_entities:
            async_add_entities(new_entities)

    _add_missing()
    entry.async_on_unload(coordinator.async_add_listener(_add_missing))


class _LightOptionSelect(CoordinatorEntity[AlienwareCoordinator], SelectEntity):
    """灯的一个「选项型」参数（效果 / 节奏）的通用下拉。

    继承 CoordinatorEntity 的原因同 light：灯那边改了参数，这里要跟着回显。
    """

    kind: ClassVar[str]
    options_key: ClassVar[str]      # App 报的可选值数组，如 "effects"
    current_key: ClassVar[str]      # App 报的当前值，如 "effect" / "tempo_title"
    payload_key: ClassVar[str]      # 回写给 App 的键名
    suffix: ClassVar[str]           # 实体名后缀，如「效果」
    _attr_has_entity_name = True

    def __init__(self, coordinator: AlienwareCoordinator, light_id: str) -> None:
        super().__init__(coordinator)
        self._light_id = light_id
        serial = (coordinator.data or {}).get("serial") or coordinator.entry.entry_id
        self._attr_unique_id = f"{serial}_{self.kind}_{light_id}"

    @property
    def _item(self) -> dict[str, Any]:
        for item in (self.coordinator.data or {}).get("lights", []):
            if item.get("id") == self._light_id:
                return item
        return {}

    @property
    def name(self) -> str:
        # 灯实体叫「灯」，这里叫「灯 效果」；外设的灯名带了设备短名前缀时剥掉，
        # 否则会变成「AW558 AW558 灯 效果」
        item = self._item
        raw = str(item.get("name") or self._light_id)
        label = item.get("label")
        if label and raw.startswith(str(label)):
            raw = raw[len(str(label)):].strip() or raw
        return f"{raw} {self.suffix}"

    @property
    def device_info(self):
        return self.coordinator.device_info_for(self._item)

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success and bool(self._item)

    @property
    def options(self) -> list[str]:
        return list(self._item.get(self.options_key) or [])

    @property
    def current_option(self) -> str | None:
        value = self._item.get(self.current_key)
        # App 报了个不在列表里的值（旧版 App / 官方动画名）时返回 None，
        # 让 HA 显示「未知」而不是硬塞一个下拉里没有的选项
        return value if value in self.options else None

    async def async_select_option(self, option: str) -> None:
        try:
            await self.coordinator.api.async_set_light(
                self._light_id, {self.payload_key: option}
            )
        except AlienwareError as err:
            raise HomeAssistantError(f"设置{self.suffix}失败：{err}") from err
        # 不等回读：App 要跟硬件握手，先把目标值写进本地数据，界面立刻跟手
        self.coordinator.async_apply_light_patch(
            self._light_id, {self.current_key: option}
        )


class AlienwareEffectSelect(_LightOptionSelect):
    """效果：渐变 / 脉冲 / 常亮 / 呼吸 …"""

    kind = "effect"
    options_key = "effects"
    current_key = "effect"
    payload_key = "effect"
    suffix = "效果"
    _attr_icon = "mdi:animation-play"


class AlienwareTempoSelect(_LightOptionSelect):
    """节奏快慢：慢 / 中 / 快。

    AW558 是官方 BacklitTempo 三档；机身灯区在 App 里是毫秒值，上报时折成档位。
    """

    kind = "tempo"
    options_key = "tempos"
    current_key = "tempo_title"
    payload_key = "tempo"
    suffix = "节奏"
    _attr_icon = "mdi:speedometer"
