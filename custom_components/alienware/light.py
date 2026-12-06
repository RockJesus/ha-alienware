"""灯实体。

App 端把所有可控灯（键盘、机身灯带、触控板、AW558 鼠标）都摊平到同一个
lights 数组里，HA 这边就不需要区分来源，插拔外设也只是数组多一项。
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_EFFECT,
    ATTR_RGB_COLOR,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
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
            if not light_id or light_id in known:
                continue
            known.add(light_id)
            new_entities.append(AlienwareLight(coordinator, light_id))
        if new_entities:
            async_add_entities(new_entities)

    _add_missing()
    entry.async_on_unload(coordinator.async_add_listener(_add_missing))


class AlienwareLight(CoordinatorEntity[AlienwareCoordinator], LightEntity):
    """继承 CoordinatorEntity 是关键：否则协调器数据变了实体不重绘，
    用 select 切效果时灯实体的 effect 会一直停在上一次的值。"""

    _attr_has_entity_name = True
    _attr_assumed_state = False

    def __init__(self, coordinator: AlienwareCoordinator, light_id: str) -> None:
        super().__init__(coordinator)
        self._light_id = light_id
        serial = (coordinator.data or {}).get("serial") or coordinator.entry.entry_id
        self._attr_unique_id = f"{serial}_{light_id}"

    # ---- 基础信息每次从 coordinator 现取，避免外设热插拔后名字对不上 ----
    @property
    def _item(self) -> dict[str, Any]:
        for item in (self.coordinator.data or {}).get("lights", []):
            if item.get("id") == self._light_id:
                return item
        return {}

    # App 的 kind 决定这个灯能做什么：
    #   rgb        —— 11 盏真能下发颜色的硬件灯
    #   brightness —— 宏键，官方只支持亮度（颜色无处下发）
    #   switch     —— 电源键，映射的是 App 里的灯效开关，不是可调光灯
    #   group      —— 聚合灯与外设灯（键盘 / 整机 / AW558），颜色和效果都照常支持
    # 硬把宏键做成 RGB 灯，用户调色会静默失败，比少一个色轮难受得多。
    @property
    def _kind(self) -> str:
        return str(self._item.get("kind") or "rgb")

    @property
    def color_mode(self) -> ColorMode:
        if self._kind == "switch":
            return ColorMode.ONOFF
        if self._kind == "brightness":
            return ColorMode.BRIGHTNESS
        return ColorMode.RGB

    @property
    def supported_color_modes(self) -> set[ColorMode]:
        return {self.color_mode}

    @property
    def supported_features(self) -> LightEntityFeature:
        # 判断标准是「App 有没有报 effects」，不是 kind：AW558 这类外设灯是 group，
        # 但它有自己的一整套预设动画，一样要能在 HA 里挑
        if self._kind in ("switch", "brightness"):
            return LightEntityFeature(0)
        return LightEntityFeature.EFFECT if self._item.get("effects") else LightEntityFeature(0)

    @property
    def name(self) -> str:
        item = self._item
        raw = str(item.get("name") or self._light_id)
        # 实体已经挂在「AW558」这台设备下（has_entity_name），名字再带一遍设备名
        # 就成了「AW558 AW558 灯」，所以把前缀剥掉
        label = item.get("label")
        if label and raw.startswith(str(label)):
            stripped = raw[len(str(label)):].strip()
            if stripped:
                return stripped
        return raw

    @property
    def device_info(self):
        # 机身灯区归「Alienware 机身」，外设灯（AW558）归外设自己的设备卡
        return self.coordinator.device_info_for(self._item)

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success and bool(self._item)

    @property
    def effect_list(self) -> list[str] | None:
        effects = self._item.get("effects")
        return list(effects) if effects else None

    @property
    def effect(self) -> str | None:
        return self._item.get("effect")

    @property
    def is_on(self) -> bool:
        item = self._item
        if self._kind == "switch":
            return bool(item.get("on"))
        return bool(item.get("on")) and int(item.get("brightness") or 0) > 0

    @property
    def brightness(self) -> int | None:
        # ONOFF 灯不能报亮度，否则 HA 会持续警告色域不支持
        if self._kind == "switch":
            return None
        pct = self._item.get("brightness")
        if pct is None:
            return None
        return max(0, min(255, round(int(pct) * 255 / 100)))

    @property
    def rgb_color(self) -> tuple[int, int, int] | None:
        # 宏键只吃亮度、电源键是开关，这两类不报颜色；group（键盘 / 整机 / 外设）要报
        if self._kind in ("switch", "brightness"):
            return None
        rgb = self._item.get("rgb")
        if not rgb or len(rgb) != 3:
            return None
        return (int(rgb[0]), int(rgb[1]), int(rgb[2]))

    async def async_turn_on(self, **kwargs: Any) -> None:
        payload: dict[str, Any] = {"on": True}

        if ATTR_BRIGHTNESS in kwargs:
            # 0 会被 App 端理解成关灯，所以下限压到 1
            payload["brightness"] = max(1, round(kwargs[ATTR_BRIGHTNESS] * 100 / 255))
        elif not self.is_on:
            # 从关到开但没给亮度：给 100，否则 App 端会按 0 亮度开灯等于没开
            payload["brightness"] = 100

        if ATTR_RGB_COLOR in kwargs:
            payload["rgb"] = [int(c) for c in kwargs[ATTR_RGB_COLOR]]
        if ATTR_EFFECT in kwargs:
            payload["effect"] = kwargs[ATTR_EFFECT]

        await self._send(payload)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._send({"on": False})

    async def _send(self, payload: dict[str, Any]) -> None:
        try:
            await self.coordinator.api.async_set_light(self._light_id, payload)
        except AlienwareError as err:
            raise HomeAssistantError(f"下发失败：{err}") from err
        # 不等回读：App 写硬件要时间，先把目标值写进本地数据，界面立刻跟手
        self.coordinator.async_apply_light_patch(self._light_id, payload)
